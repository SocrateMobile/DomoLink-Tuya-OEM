"""Lock platform for DomoLink Tuya OEM smart locks (Konyks jtmspro, Tuya ms, etc.)."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.lock import LockEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TuyaOEMDataCoordinator

_LOGGER = logging.getLogger(__name__)

LOCK_CATEGORIES = {"jtmspro", "ms", "videolock", "szms"}


def _dp_attr(info: Any, attr: str, default: Any = None) -> Any:
    """Safely read an attribute from either a ParsedDP dataclass or a dict."""
    if info is None:
        return default
    if isinstance(info, dict):
        return info.get(attr, default)
    return getattr(info, attr, default)


def _find_dp_by_codes(
    parsed_dps: dict[str, Any],
    codes: tuple[str, ...],
    *,
    writable_only: bool = False,
    dp_type: str | None = None,
) -> tuple[str | None, Any]:
    """Locate a DP id and metadata matching any of the given semantic codes."""
    for target in codes:
        for dp_id, info in parsed_dps.items():
            code = str(_dp_attr(info, "code") or dp_id).lower()
            if code != target:
                continue
            if writable_only and not _dp_attr(info, "writable", False):
                continue
            info_type = str(_dp_attr(info, "dp_type") or _dp_attr(info, "type") or "").lower()
            if dp_type and info_type != dp_type:
                continue
            return str(dp_id), info
    return None, None


def is_smart_lock_device(dev: dict[str, Any]) -> bool:
    """Return True if a Tuya device represents a smart door lock."""
    cat = str(dev.get("category") or "").lower()
    if cat in LOCK_CATEGORIES:
        return True
    parsed = (dev.get("caps") or {}).get("parsed_dps") or {}
    codes = {str(_dp_attr(info, "code") or k).lower() for k, info in parsed.items()}
    return bool(codes & {"manual_lock", "lock_motor_state", "remote_no_dp_key", "unlock_app"})


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Tuya OEM smart lock entities."""
    entry_store = hass.data[DOMAIN][entry.entry_id]
    coordinator: TuyaOEMDataCoordinator = (
        entry_store["coordinator"] if isinstance(entry_store, dict) else entry_store
    )
    entities: list[LockEntity] = []
    for dev_id, dev in (coordinator.data or {}).items():
        if is_smart_lock_device(dev):
            entities.append(DomoLinkTuyaLock(coordinator, dev_id))
    async_add_entities(entities)


class DomoLinkTuyaLock(CoordinatorEntity[TuyaOEMDataCoordinator], LockEntity):
    """Home Assistant LockEntity for Tuya / Konyks smart locks."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, coordinator: TuyaOEMDataCoordinator, device_id: str) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        self._attr_unique_id = f"{DOMAIN}_{device_id}_lock"

    def _dev(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get(self._device_id, {})

    def _parsed(self) -> dict[str, Any]:
        return (self._dev().get("caps") or {}).get("parsed_dps") or {}

    @property
    def device_info(self) -> DeviceInfo:
        dev = self._dev()
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=dev.get("name") or f"Serrure {self._device_id[:6]}",
            manufacturer=dev.get("brand_name") or "Tuya OEM",
            model=dev.get("product_name") or dev.get("category") or "Smart Lock",
        )

    @property
    def available(self) -> bool:
        return bool(self._dev().get("online", True))

    @property
    def is_locked(self) -> bool | None:
        """Return True when the lock bolt is engaged (locked)."""
        dev = self._dev()
        parsed = self._parsed()
        raw_dps = dev.get("dps_status") or {}

        state_dp, state_info = _find_dp_by_codes(parsed, ("lock_motor_state",))
        if state_dp is not None:
            val = raw_dps.get(state_dp, _dp_attr(state_info, "value"))
            if isinstance(val, bool):
                # On Tuya jtmspro/ms locks, lock_motor_state False = locked, True = unlocked
                return not val

        manual_dp, manual_info = _find_dp_by_codes(parsed, ("manual_lock",))
        if manual_dp is not None:
            val = raw_dps.get(manual_dp, _dp_attr(manual_info, "value"))
            if isinstance(val, bool):
                return val

        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        parsed = self._parsed()
        raw_dps = self._dev().get("dps_status") or {}
        attrs: dict[str, Any] = {}
        door_dp, door_info = _find_dp_by_codes(parsed, ("closed_opened",))
        if door_dp is not None:
            attrs["door_state"] = raw_dps.get(door_dp, _dp_attr(door_info, "value"))
        unlock_dp, _ = _find_dp_by_codes(
            parsed, ("unlock_app", "unlock_ble"), writable_only=True, dp_type="bool"
        )
        attrs["remote_unlock_supported"] = unlock_dp is not None
        return attrs

    async def async_lock(self, **kwargs: Any) -> None:
        """Lock the smart lock (usable directly in Home Assistant automations)."""
        parsed = self._parsed()
        manual_dp, _ = _find_dp_by_codes(
            parsed, ("manual_lock",), writable_only=True, dp_type="bool"
        )
        if manual_dp is not None:
            await self.coordinator.async_send_command(
                self._device_id, [{"code": manual_dp, "value": True}]
            )
            self.coordinator.async_schedule_delayed_refresh(3.5)
            return

        motor_dp, _ = _find_dp_by_codes(
            parsed, ("lock_motor_state",), writable_only=True, dp_type="bool"
        )
        if motor_dp is not None:
            await self.coordinator.async_send_command(
                self._device_id, [{"code": motor_dp, "value": False}]
            )
            self.coordinator.async_schedule_delayed_refresh(3.5)
            return

        _LOGGER.warning(
            "Lock %s has no writable manual_lock/lock_motor_state DP to lock remotely",
            self._device_id,
        )

    async def async_unlock(self, **kwargs: Any) -> None:
        """Unlock the smart lock when a writable unlock DP is exposed."""
        parsed = self._parsed()
        unlock_dp, _ = _find_dp_by_codes(
            parsed, ("unlock_app", "unlock_ble", "lock_motor_state"), writable_only=True, dp_type="bool"
        )
        if unlock_dp is not None:
            await self.coordinator.async_send_command(
                self._device_id, [{"code": unlock_dp, "value": True}]
            )
            self.coordinator.async_schedule_delayed_refresh(3.5)
            return

        _LOGGER.warning(
            "Remote unlock on %s (category=%s) is protected by Tuya dynamic key (remote_no_dp_key) "
            "and cannot be triggered via standard DP write",
            self._device_id,
            self._dev().get("category"),
        )
