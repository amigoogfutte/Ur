"""Reglerne for hvornår uret ringer. Ren Python uden Home Assistant, så de kan testes for sig."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, tzinfo

_TID = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DOEGN = 24 * 3600

# nøgle: (navn, slået til fra start)
HELLIGDAGE = {
    "nytaarsdag": ("Nytårsdag", True),
    "skaertorsdag": ("Skærtorsdag", True),
    "langfredag": ("Langfredag", True),
    "paaskedag": ("Påskedag", True),
    "paaske2": ("2. påskedag", True),
    "maj1": ("1. maj", False),
    "himmelfart": ("Kristi himmelfart", True),
    "pinsedag": ("Pinsedag", True),
    "pinse2": ("2. pinsedag", True),
    "grundlov": ("Grundlovsdag", False),
    "juleaften": ("Juleaften", False),
    "juledag": ("Juledag", True),
    "jul2": ("2. juledag", True),
    "nytaarsaften": ("Nytårsaften", False),
}


def paaske(aar: int) -> date:
    """Påskedag (Gauss/Meeus)."""
    a, b, c = aar % 19, aar // 100, aar % 100
    d, e, f = b // 4, b % 4, (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    n = h + l - 7 * m + 114
    return date(aar, n // 31, n % 31 + 1)


def helligdage(aar: int) -> dict[str, date]:
    p = paaske(aar)
    return {
        "nytaarsdag": date(aar, 1, 1),
        "skaertorsdag": p - timedelta(3),
        "langfredag": p - timedelta(2),
        "paaskedag": p,
        "paaske2": p + timedelta(1),
        "maj1": date(aar, 5, 1),
        "himmelfart": p + timedelta(39),
        "pinsedag": p + timedelta(49),
        "pinse2": p + timedelta(50),
        "grundlov": date(aar, 6, 5),
        "juleaften": date(aar, 12, 24),
        "juledag": date(aar, 12, 25),
        "jul2": date(aar, 12, 26),
        "nytaarsaften": date(aar, 12, 31),
    }


def _dato(x) -> str | None:
    try:
        return date.fromisoformat(x).isoformat() if isinstance(x, str) and len(x) == 10 else None
    except ValueError:
        return None


def rens(d: dict) -> dict:
    """Behold kun kendte felter med gyldige værdier. Ugyldige alarmer giver fejl i stedet for at forsvinde stille."""
    ud: dict = {"alarmer": [], "undtagelser": {}, "perioder": [], "notify": ""}
    alarmer = d.get("alarmer", [])
    if not isinstance(alarmer, list) or len(alarmer) > 20:
        raise ValueError("For mange alarmer")
    for a in alarmer:
        if not isinstance(a, dict) or not isinstance(a.get("tid"), str) or not _TID.match(a["tid"]):
            raise ValueError("En alarm mangler et gyldigt tidspunkt")
        dage = a.get("dage") if isinstance(a.get("dage"), list) else []
        dage = sorted({x for x in dage if type(x) is int and 0 <= x <= 6})
        dato = _dato(a.get("dato"))
        if not dage and not dato:
            raise ValueError("En alarm mangler ugedage eller dato")
        ud["alarmer"].append({
            "id": str(a.get("id") or "")[:40], "tid": a["tid"], "navn": str(a.get("navn") or "")[:60],
            "dage": [] if dato else dage, "dato": dato, "til": bool(a.get("til", True)),
        })
    ud["alarmer"].sort(key=lambda a: (a["tid"], a["navn"]))
    und = d.get("undtagelser")
    if isinstance(und, dict):
        ud["undtagelser"] = {k: v for k, v in und.items() if _dato(k) and v in ("fri", "ring")}
    for p in d.get("perioder") or []:
        if not isinstance(p, dict):
            continue
        fra, til = _dato(p.get("fra")), _dato(p.get("til"))
        if not fra or not til or til < fra:
            raise ValueError("En periode har ugyldige datoer")
        ud["perioder"].append({"id": str(p.get("id") or "")[:40], "fra": fra, "til": til, "navn": str(p.get("navn") or "")[:60]})
    ud["perioder"].sort(key=lambda p: p["fra"])
    h = d.get("helligdage")
    ud["helligdage"] = [k for k in HELLIGDAGE if k in h] if isinstance(h, list) else [k for k, v in HELLIGDAGE.items() if v[1]]
    n = d.get("notify")
    if isinstance(n, str) and re.match(r"^mobile_app_[a-z0-9_]{1,100}$", n):
        ud["notify"] = n
    return ud


def hvorfor_fri(cfg: dict, dag: date) -> str | None:
    """Grunden til at uret ikke ringer den dag – eller None, hvis det må ringe."""
    iso = dag.isoformat()
    und = cfg["undtagelser"].get(iso)
    if und == "ring":
        return None
    if und == "fri":
        return "Fri"
    for p in cfg["perioder"]:
        if p["fra"] <= iso <= p["til"]:
            return p["navn"] or "Fri"
    for k, d in helligdage(dag.year).items():
        if d == dag and k in cfg["helligdage"]:
            return HELLIGDAGE[k][0]
    return None


def ringer(cfg: dict, tz: tzinfo, fra: float, til: float) -> list[dict]:
    """Alle ringninger i tidsrummet (fra, til] som epoch-sekunder."""
    dag = datetime.fromtimestamp(fra, tz).date()
    slut = datetime.fromtimestamp(til, tz).date()
    ud: dict[int, dict] = {}
    while dag <= slut:
        fri = hvorfor_fri(cfg, dag)
        for a in cfg["alarmer"]:
            if not a["til"]:
                continue
            if a["dato"]:
                if a["dato"] != dag.isoformat():
                    continue  # en engangsalarm er valgt til netop den dato og ringer også på en fridag
            elif fri or dag.weekday() not in a["dage"]:
                continue
            t = int(datetime.combine(dag, time.fromisoformat(a["tid"]), tz).timestamp())
            if fra < t <= til:
                ud.setdefault(t, {"ts": t, "dato": dag.isoformat(), "tid": a["tid"], "navn": a["navn"]})
        dag += timedelta(1)
    return [ud[t] for t in sorted(ud)]


def status(cfg: dict, tz: tzinfo, hentet: dict | None, nu: float) -> str:
    """Passer alarmerne på iPhonen med appen? 'aldrig', 'ok' eller 'gammel'."""
    if not hentet:
        return "aldrig"
    graense = min(nu + DOEGN, hentet["ts"] + DOEGN)
    har = {t for t in hentet["ringer"] if nu < t <= graense}
    skal = {r["ts"] for r in ringer(cfg, tz, nu, graense)} if graense > nu else set()
    if har != skal:
        return "gammel"
    if nu > hentet["ts"] + DOEGN and ringer(cfg, tz, nu, nu + DOEGN):
        return "gammel"
    return "ok"


def boer_advare(cfg: dict, tz: tzinfo, hentet: dict | None, nu: float, timer: int = 12) -> bool:
    """Sandt hvis en ringning de næste timer mangler på iPhonen, eller en aflyst alarm stadig står der."""
    if not hentet:
        return False  # genvejen er ikke sat op endnu
    til = nu + timer * 3600
    skal = {r["ts"] for r in ringer(cfg, tz, nu, til)}
    return skal != {t for t in hentet["ringer"] if nu < t <= til}


def morgenalarm(cfg: dict, tz: tzinfo, dag: date) -> int | None:
    """Dagens første ringning før kl. 12 som epoch-sekunder. En alarm om eftermiddagen gør ikke dagen til en tidlig dag."""
    fra = datetime.combine(dag, time(0), tz).timestamp() - 1
    til = datetime.combine(dag, time(11, 59), tz).timestamp()
    r = ringer(cfg, tz, fra, til)
    return r[0]["ts"] if r else None
