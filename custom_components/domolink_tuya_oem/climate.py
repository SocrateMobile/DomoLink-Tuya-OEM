"""Climate platform for DomoLink Tuya OEM (supports string & numeric DP thermostats / fil-pilote)."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TuyaOEMDataCoordinator
from .dp_registry import parse_device_capabilities

_LOGGER = logging.getLogger(__name__)


def _resolve_climate_caps(dev_data: dict[str, Any]) -> dict[str, Any]:
    """Return climate_caps from coordinator device dict (or compute on the fly)."""
    caps = dev_data.get("climate_caps")
    if isinstance(caps, dict) and caps:
        return caps
    parsed = parse_device_capabilities(dev_data)
    return parsed.get("climate_caps") or {}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Tuya OEM thermostats & fil-pilote heaters."""
    coordinator: TuyaOEMDataCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    brand_name: str = hass.data[DOMAIN][entry.entry_id]["brand_name"]

    entities: list[TuyaOEMClimate] = []
    for dev_id, dev_data in coordinator.data.items():
        category = dev_data.get("category", "").lower()
        dps = dev_data.get("dps_status") or dev_data.get("dps") or {}
        caps = _resolve_climate_caps(dev_data)
        if category in ("wk", "wkf", "qn", "kt", "rs") or "temp_set" in dps or caps.get("temp_set_dp"):
            entities.append(TuyaOEMClimate(coordinator, dev_id, brand_name))

    async_add_entities(entities)


class TuyaOEMClimate(CoordinatorEntity[TuyaOEMDataCoordinator], ClimateEntity):
    """Representation of a Tuya OEM Thermostat / Fil-pilote Heater."""

    _enable_turn_on_off_backwards_compatibility = False

    def __init__(
        self,
        coordinator: TuyaOEMDataCoordinator,
        device_id: str,
        brand_name: str,
    ) -> None:
        """Initialize climate entity."""
        super().__init__(coordinator)
        self.device_id = device_id
        self.brand_name = brand_name

        dev = coordinator.data.get(device_id, {})
        base_name = dev.get("name") or dev.get("custom_name") or f"Thermostat {device_id}"

        self._attr_name = base_name
        self._attr_unique_id = f"{device_id}_climate"
        self._attr_temperature_unit = UnitOfTemperature.CELSIUS
        self._attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]

        caps = _resolve_climate_caps(dev)
        self._caps: dict[str, Any] = caps

        features = (
            ClimateEntityFeature.TARGET_TEMPERATURE
            | ClimateEntityFeature.TURN_ON
            | ClimateEntityFeature.TURN_OFF
        )
        mode_opts = caps.get("mode_options") or []
        if mode_opts:
            features |= ClimateEntityFeature.PRESET_MODE
            self._attr_preset_modes = [str(m) for m in mode_opts]
        else:
            self._attr_preset_modes = None
        self._attr_supported_features = features

        if caps.get("min_temp") is not None:
            self._attr_min_temp = float(caps["min_temp"])
        if caps.get("max_temp") is not None:
            self._attr_max_temp = float(caps["max_temp"])
        if caps.get("temp_step") is not None:
            self._attr_target_temperature_step = float(caps["temp_step"])

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=base_name,
            manufacturer=f"Tuya ({brand_name})",
            model=dev.get("product_name") or dev.get("model") or "Tuya OEM Thermostat",
        )
        self._update_state_from_coordinator()

    def _get_dp(self, dps: dict[str, Any], dp_key: str | None, fallback_code: str) -> Any:
        if dp_key and dp_key in dps:
            return dps[dp_key]
        if fallback_code in dps:
            return dps[fallback_code]
        return None

    def _norm_temp(self, val: Any, scale: float | None = None) -> float | None:
        if val is None or isinstance(val, bool):
            return None
        try:
            num = float(val)
        except (TypeError, ValueError):
            return None
        if scale and scale > 1:
            return round(num / scale, 1)
        return round(num / 10.0, 1) if abs(num) > 65 else num

    def _update_state_from_coordinator(self) -> None:
        """Update internal attributes from coordinator data."""
        dev = self.coordinator.data.get(self.device_id, {})
        dps = dev.get("dps_status") or dev.get("dps") or {}
        caps = _resolve_climate_caps(dev)
        if caps:
            self._caps = caps

        val_cur = self._get_dp(dps, self._caps.get("temp_current_dp"), "temp_current")
        self._attr_current_temperature = self._norm_temp(val_cur, self._caps.get("temp_current_scale"))

        val_tgt = self._get_dp(dps, self._caps.get("temp_set_dp"), "temp_set")
        self._attr_target_temperature = self._norm_temp(val_tgt, self._caps.get("temp_set_scale"))

        power_val = self._get_dp(dps, self._caps.get("power_dp"), "switch")
        is_on = bool(power_val) if power_val is not None else True
        self._attr_hvac_mode = HVACMode.HEAT if is_on else HVACMode.OFF

        if self._attr_preset_modes:
            mode_val = self._get_dp(dps, self._caps.get("mode_dp"), "mode")
            if mode_val is None:
                mode_val = self._get_dp(dps, self._caps.get("cur_mode_dp"), "cur_mode")
            self._attr_preset_mode = str(mode_val) if mode_val is not None else None

    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_state_from_coordinator()
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Return True if device is online."""
        dev = self.coordinator.data.get(self.device_id, {})
        return bool(dev.get("online", True))

    @property
    def entity_picture(self) -> str | None:
        """Return product photo from Tuya."""
        dev = self.coordinator.data.get(self.device_id, {})
        return dev.get("icon_url") or None

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set target temperature."""
        if ATTR_TEMPERATURE in kwargs:
            target = float(kwargs[ATTR_TEMPERATURE])
            dev = self.coordinator.data.get(self.device_id, {})
            dps = dev.get("dps_status") or dev.get("dps") or {}
            dp_key = self._caps.get("temp_set_dp") or "temp_set"
            scale = self._caps.get("temp_set_scale") or 1.0
            current_raw = self._get_dp(dps, dp_key, "temp_set")
            if scale > 1 or (isinstance(current_raw, (int, float)) and abs(current_raw) > 65):
                raw_target = int(round(target * (scale if scale > 1 else 10)))
            else:
                raw_target = int(round(target))
            await self.coordinator.async_send_command(
                self.device_id, [{"code": str(dp_key), "value": raw_target}]
            )

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set HVAC mode (HEAT / OFF)."""
        dp_key = self._caps.get("power_dp") or "switch"
        value = hvac_mode != HVACMode.OFF
        await self.coordinator.async_send_command(
            self.device_id, [{"code": str(dp_key), "value": value}]
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set thermostat / fil-pilote preset mode (hot, eco, cold, comfortable1, comfortable2, auto)."""
        dp_key = self._caps.get("mode_dp") or "mode"
        await self.coordinator.async_send_command(
            self.device_id, [{"code": str(dp_key), "value": str(preset_mode)}]
        )
