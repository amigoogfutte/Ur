"""Til/fra fra Ur: ringer uret om morgenen i dag og i morgen?"""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity

from .vagt import UrEntity, Vagt, tilfoej


class UrRinger(UrEntity, BinarySensorEntity):
    def __init__(self, vagt: Vagt, uid: str, noegle: str, navn: str, dage: int) -> None:
        super().__init__(vagt, uid, noegle, navn, "mdi:alarm-check")
        self._dage = dage

    @property
    def is_on(self) -> bool:
        return self.vagt.morgen(self.uid, self._dage) is not None


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    tilfoej(hass, async_add_entities, lambda v, u: [
        UrRinger(v, u, "ringer_i_dag", "Ringer i dag", 0),
        UrRinger(v, u, "ringer_i_morgen", "Ringer i morgen", 1),
    ])
