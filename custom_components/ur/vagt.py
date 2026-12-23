"""Holder styr på, hvornår hver brugers ur ringer, så resten af huset kan følge med."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from . import logik
from .const import DOMAIN


class Vagt:
    """Brugernes alarmer i hukommelsen. Giver entiteterne besked, når noget ændrer sig, og hvert minut."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.cfg: dict[str, dict] = {}
        self.navne: dict[str, str] = {}
        self.lyttere: set[Callable[[], None]] = set()
        self.nye: list[Callable[[str], None]] = []

    async def saet(self, uid: str, cfg: dict) -> None:
        ny = uid not in self.cfg
        if ny:
            bruger = await self.hass.auth.async_get_user(uid)
            self.navne[uid] = (bruger.name if bruger else None) or "ukendt"
        self.cfg[uid] = cfg
        if ny:
            for f in self.nye:
                f(uid)
        self.opdater()

    @callback
    def opdater(self, _nu: datetime | None = None) -> None:
        for f in list(self.lyttere):
            f()

    def start(self) -> CALLBACK_TYPE:
        return async_track_time_change(self.hass, self.opdater, second=0)

    def naeste(self, uid: str) -> int | None:
        nu = dt_util.utcnow().timestamp()
        r = logik.ringer(self.cfg[uid], dt_util.get_default_time_zone(), nu, nu + 60 * logik.DOEGN)
        return r[0]["ts"] if r else None

    def morgen(self, uid: str, dage: int) -> int | None:
        return logik.morgenalarm(self.cfg[uid], dt_util.get_default_time_zone(), dt_util.now().date() + timedelta(dage))


class UrEntity(Entity):
    """Fælles for urets entiteter: én enhed pr. bruger."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, vagt: Vagt, uid: str, noegle: str, navn: str, ikon: str) -> None:
        self.vagt, self.uid = vagt, uid
        self._attr_unique_id = f"{uid}_{noegle}"
        self._attr_name = navn
        self._attr_icon = ikon
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, uid)}, name=f"Ur {vagt.navne[uid]}", entry_type=DeviceEntryType.SERVICE
        )

    async def async_added_to_hass(self) -> None:
        self.vagt.lyttere.add(self.async_write_ha_state)
        self.async_on_remove(lambda: self.vagt.lyttere.discard(self.async_write_ha_state))


def tilfoej(hass: HomeAssistant, async_add_entities, lav: Callable[[Vagt, str], list[Entity]]) -> None:
    """Opret entiteter for alle brugere, også dem der først stiller en alarm senere."""
    vagt: Vagt = hass.data[DOMAIN]["vagt"]

    @callback
    def ny(uid: str) -> None:
        async_add_entities(lav(vagt, uid))

    vagt.nye.append(ny)
    for uid in list(vagt.cfg):
        ny(uid)
