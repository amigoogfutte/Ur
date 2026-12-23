"""Tidspunkter fra Ur: næste alarm og morgenens alarm i dag og i morgen."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.util import dt as dt_util

from .vagt import UrEntity, Vagt, tilfoej


class UrTid(UrEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, vagt: Vagt, uid: str, noegle: str, navn: str, ikon: str, find: Callable[[], int | None]) -> None:
        super().__init__(vagt, uid, noegle, navn, ikon)
        self._find = find

    @property
    def native_value(self) -> datetime | None:
        ts = self._find()
        return dt_util.utc_from_timestamp(ts) if ts is not None else None


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    tilfoej(hass, async_add_entities, lambda v, u: [
        UrTid(v, u, "naeste", "Næste alarm", "mdi:alarm", lambda: v.naeste(u)),
        UrTid(v, u, "morgen_i_dag", "Morgenalarm i dag", "mdi:weather-sunset-up", lambda: v.morgen(u, 0)),
        UrTid(v, u, "morgen_i_morgen", "Morgenalarm i morgen", "mdi:weather-sunset-up", lambda: v.morgen(u, 1)),
    ])
