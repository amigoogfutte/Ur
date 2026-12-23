"""Ur: vækkeur med datoer, hvor det ikke skal ringe.

Appen gemmer hver brugers alarmer i /config/ur/<bruger-id>.json. Selve ringningen klares af
iPhonens eget ur: genvejen "Ur" kalder handlingen ur.hent, som svarer med de tidspunkter, der
skal ringe det næste døgn, og opretter dem som rigtige alarmer.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path

from aiohttp import web

from homeassistant.components import frontend
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from . import logik
from .vagt import Vagt
from .const import APP_URL, DOMAIN, MAX_BODY_BYTES, PANEL_URL_PATH, STORAGE_DIR

_LOGGER = logging.getLogger(__name__)
WWW = Path(__file__).parent / "www"
PLATFORMS = ["binary_sensor", "sensor"]
_USER_RE = re.compile(r"^[A-Za-z0-9]{8,64}$")


class Store:
    """Én fil pr. bruger: {"cfg": {...}, "hentet": {"ts": ..., "ringer": [...]}}."""

    def __init__(self, root: str) -> None:
        self.root = Path(root)
        self._laas = threading.Lock()

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def _fil(self, uid: str) -> Path:
        if not _USER_RE.match(uid):
            raise ValueError("Ukendt bruger")
        return self.root / f"{uid}.json"

    def laes(self, uid: str) -> dict:
        """Tom dict hvis brugeren ikke har gemt noget. En ødelagt fil giver fejl, så genvejen stopper."""
        f = self._fil(uid)
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}

    def opdater(self, uid: str, felt: str, vaerdi) -> dict:
        with self._laas:
            d = self.laes(uid)
            d[felt] = vaerdi
            f = self._fil(uid)
            tmp = f.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
            return d

    def alle(self) -> dict[str, dict]:
        ud = {}
        for f in self.root.glob("*.json"):
            try:
                ud[f.stem] = self.laes(f.stem)
            except (OSError, ValueError):
                _LOGGER.warning("Ur: kunne ikke læse %s", f)
        return ud


class DataView(HomeAssistantView):
    """GET: alarmer, fridage og de næste ringninger. POST: gem alarmer og fridage."""

    url = "/api/ur/data"
    name = "api:ur:data"
    requires_auth = True

    def __init__(self, hass: HomeAssistant, store: Store) -> None:
        self.hass, self.store = hass, store

    def _svar(self, d: dict) -> web.Response:
        cfg = logik.rens(d.get("cfg") or {})
        nu = dt_util.utcnow().timestamp()
        tz = dt_util.get_default_time_zone()
        aar = dt_util.now().year
        return self.json({
            "cfg": cfg,
            "gemt": bool(d.get("cfg")),
            "nu": nu,
            "naeste": logik.ringer(cfg, tz, nu, nu + 60 * logik.DOEGN)[:5],
            "status": logik.status(cfg, tz, d.get("hentet"), nu),
            "hentet": (d.get("hentet") or {}).get("ts"),
            "helligdagsnavne": {k: v[0] for k, v in logik.HELLIGDAGE.items()},
            "helligdagsdatoer": {x.isoformat(): k for a in range(aar - 1, aar + 4) for k, x in logik.helligdage(a).items()},
            "telefoner": sorted(s for s in self.hass.services.async_services().get("notify", {}) if s.startswith("mobile_app_")),
        })

    async def get(self, request: web.Request) -> web.Response:
        try:
            d = await self.hass.async_add_executor_job(self.store.laes, request["hass_user"].id)
        except (OSError, ValueError):
            return self.json_message("Kunne ikke læse dine alarmer", 500)
        return self._svar(d)

    async def post(self, request: web.Request) -> web.Response:
        body = await request.read()
        if len(body) > MAX_BODY_BYTES:
            return self.json_message("For stor", 413)
        try:
            obj = json.loads(body)
            if not isinstance(obj, dict):
                raise ValueError("Forkert indhold")
            cfg = logik.rens(obj)
        except (ValueError, TypeError) as err:
            return self.json_message(str(err) or "Ugyldige data", 400)
        try:
            d = await self.hass.async_add_executor_job(self.store.opdater, request["hass_user"].id, "cfg", cfg)
        except (OSError, ValueError):
            return self.json_message("Kunne ikke gemme", 500)
        vagt = self.hass.data.get(DOMAIN, {}).get("vagt")
        if vagt:
            await vagt.saet(request["hass_user"].id, cfg)
        return self._svar(d)


class AppRedirectView(HomeAssistantView):
    """Kort adresse: /ur-start → appen."""

    url = "/ur-start"
    name = "ur:start"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        raise web.HTTPFound(f"{APP_URL}/index.html")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = Store(hass.config.path(STORAGE_DIR))
    await hass.async_add_executor_job(store.ensure)

    data = hass.data.setdefault(DOMAIN, {})
    if not data.get("http_registered"):
        # HTTP-ruter kan ikke fjernes igen, så de registreres kun én gang pr. opstart.
        await hass.http.async_register_static_paths([StaticPathConfig(APP_URL, str(WWW), False)])
        for view in (DataView(hass, store), AppRedirectView()):
            hass.http.register_view(view)
        data["http_registered"] = True

    vagt = data["vagt"] = Vagt(hass)
    for uid, d in (await hass.async_add_executor_job(store.alle)).items():
        if d.get("cfg"):
            await vagt.saet(uid, logik.rens(d["cfg"]))
    entry.async_on_unload(vagt.start())
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def hent(call: ServiceCall) -> dict:
        """Fejler hellere end at svare tomt: så stopper genvejen, før den sletter de gamle alarmer."""
        uid = call.context.user_id
        if not uid:
            raise HomeAssistantError("Ur: handlingen skal kaldes af en bruger")
        try:
            d = await hass.async_add_executor_job(store.laes, uid)
        except (OSError, ValueError) as err:
            raise HomeAssistantError("Ur: kunne ikke læse alarmerne") from err
        if not d.get("cfg"):
            raise HomeAssistantError("Ur: denne bruger har ikke gemt nogen alarmer i appen")
        nu = dt_util.utcnow().timestamp()
        r = logik.ringer(logik.rens(d["cfg"]), dt_util.get_default_time_zone(), nu, nu + logik.DOEGN)
        await hass.async_add_executor_job(store.opdater, uid, "hentet", {"ts": nu, "ringer": [x["ts"] for x in r]})
        # Kun alarmtiderne må ligne et klokkeslæt i svaret – genvejen finder dem med TT:MM.
        return {"alarmer": [x["tid"] for x in r]}

    hass.services.async_register(DOMAIN, "hent", hent, supports_response=SupportsResponse.ONLY)

    async def kontrol(_nu) -> None:
        """Halv ti om aftenen: giv besked, hvis iPhonen ikke har hentet de rigtige alarmer."""
        nu = dt_util.utcnow().timestamp()
        tz = dt_util.get_default_time_zone()
        for d in (await hass.async_add_executor_job(store.alle)).values():
            cfg = logik.rens(d.get("cfg") or {})
            if not cfg["notify"] or not hass.services.has_service("notify", cfg["notify"]):
                continue
            if logik.boer_advare(cfg, tz, d.get("hentet"), nu):
                await hass.services.async_call("notify", cfg["notify"], {
                    "title": "Uret på iPhonen passer ikke",
                    "message": "iPhonen har ikke hentet de nyeste alarmer. Kør genvejen Ur, eller stil alarmen selv.",
                    "data": {"push": {"interruption-level": "time-sensitive"}},
                })

    entry.async_on_unload(async_track_time_change(hass, kontrol, hour=21, minute=30, second=0))

    frontend.async_register_built_in_panel(
        hass,
        component_name="iframe",
        sidebar_title="Ur",
        sidebar_icon="mdi:alarm",
        frontend_url_path=PANEL_URL_PATH,
        config={"url": f"{APP_URL}/index.html"},
        require_admin=False,
        update=True,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    hass.data[DOMAIN].pop("vagt", None)
    hass.services.async_remove(DOMAIN, "hent")
    frontend.async_remove_panel(hass, PANEL_URL_PATH)
    return True
