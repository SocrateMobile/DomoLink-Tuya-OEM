"""Button platform for DomoLink Tuya OEM (e.g. one-tap manual clean for pet litter boxes)."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TuyaOEMDataCoordinator
from .dp_registry import parse_device_capabilities

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Tuya OEM button entities."""
    entry_store = hass.data[DOMAIN][entry.entry_id]
    coordinator: TuyaOEMDataCoordinator = (
        entry_store["coordinator"] if isinstance(entry_store, dict) else entry_store
    )
    entities: list[ButtonEntity] = []

    for dev_id, dev in (coordinator.data or {}).items():
        caps = dev.get("caps") or parse_device_capabilities(dev)
        if caps.get("device_type") != "pet":
            continue
        pet_caps = caps.get("pet_caps") or {}
        clean_dp = pet_caps.get("clean_dp")
        if clean_dp:
            clean_val = (
                pet_caps.get("clean_start_val", "cleaning")
                if pet_caps.get("clean_type") == "enum"
                else True
            )
            entities.append(
                DomoLinkTuyaActionButton(
                    coordinator=coordinator,
                    device_id=dev_id,
                    dp_id=str(clean_dp),
                    payload=clean_val,
                    key="manual_clean",
                    name="Nettoyage manuel",
                    icon="mdi:broom",
                )
            )
        empty_dp = pet_caps.get("empty_dp")
        if empty_dp:
            entities.append(
                DomoLinkTuyaActionButton(
                    coordinator=coordinator,
                    device_id=dev_id,
                    dp_id=str(empty_dp),
                    payload=True,
                    key="empty_litter",
                    name="Vidange complète",
                    icon="mdi:delete-sweep",
                )
            )
        level_dp = pet_caps.get("level_dp")
        if level_dp:
            entities.append(
                DomoLinkTuyaActionButton(
                    coordinator=coordinator,
                    device_id=dev_id,
                    dp_id=str(level_dp),
                    payload=True,
                    key="level_litter",
                    name="Lissage litière",
                    icon="mdi:waves",
                )
            )

    async_add_entities(entities)


class DomoLinkTuyaActionButton(CoordinatorEntity[TuyaOEMDataCoordinator], ButtonEntity):
    """One-tap Home Assistant ButtonEntity triggering a Tuya DP action."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TuyaOEMDataCoordinator,
        device_id: str,
        dp_id: str,
        payload: Any,
        key: str,
        name: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        self._dp_id = dp_id
        self._payload = payload
        self._attr_unique_id = f"{DOMAIN}_{device_id}_btn_{key}"
        self._attr_name = name
        self._attr_icon = icon

    def _dev(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get(self._device_id, {})

    @property
    def device_info(self) -> DeviceInfo:
        dev = self._dev()
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=dev.get("name") or f"Appareil {self._device_id[:6]}",
            manufacturer=dev.get("brand_name") or "Tuya OEM",
            model=dev.get("product_name") or dev.get("category") or "Tuya",
        )

    @property
    def available(self) -> bool:
        return bool(self._dev().get("online", True))

    async def async_press(self) -> None:
        """Send the configured DP command when pressed."""
        _LOGGER.debug(
            "Pressing button %s on %s -> DP %s = %r",
            self._attr_name,
            self._device_id,
            self._dp_id,
            self._payload,
        )
        await self.coordinator.async_send_command(
            self._device_id, [{"code": self._dp_id, "value": self._payload}]
        )
