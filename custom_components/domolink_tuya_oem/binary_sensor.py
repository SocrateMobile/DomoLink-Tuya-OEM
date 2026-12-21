"""Binary Sensor platform for DomoLink Tuya OEM."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TuyaOEMDataCoordinator
from .dp_registry import classify_device

_LOGGER = logging.getLogger(__name__)

BINARY_SENSOR_TYPES = {
    "doorcontact_state": {
        "name": "Ouverture",
        "device_class": BinarySensorDeviceClass.DOOR,
    },
    "mcs": {
        "name": "Ouverture",
        "device_class": BinarySensorDeviceClass.DOOR,
    },
    "pir": {
        "name": "Mouvement",
        "device_class": BinarySensorDeviceClass.MOTION,
    },
    "presence_state": {
        "name": "Présence",
        "device_class": BinarySensorDeviceClass.PRESENCE,
    },
    "watersensor_state": {
        "name": "Fuite d'eau",
        "device_class": BinarySensorDeviceClass.MOISTURE,
    },
    "sj": {
        "name": "Fuite d'eau",
        "device_class": BinarySensorDeviceClass.MOISTURE,
    },
    "smoke_sensor_state": {
        "name": "Fumée",
        "device_class": BinarySensorDeviceClass.SMOKE,
    },
    "ywbj": {
        "name": "Fumée",
        "device_class": BinarySensorDeviceClass.SMOKE,
    },
    "115": {
        "name": "Alerte mouvement caméra",
        "device_class": BinarySensorDeviceClass.MOTION,
    },
    "movement_detect_pic": {
        "name": "Alerte mouvement caméra",
        "device_class": BinarySensorDeviceClass.MOTION,
    },
    # Pet / Self-cleaning Cat Litter Box binary sensors
    "trash_status": {
        "name": "Bac à déchets plein",
        "device_class": BinarySensorDeviceClass.PROBLEM,
    },
    "bin_full": {
        "name": "Bac à déchets plein",
        "device_class": BinarySensorDeviceClass.PROBLEM,
    },
    "litter_full": {
        "name": "Bac à déchets plein",
        "device_class": BinarySensorDeviceClass.PROBLEM,
    },
    "cat_in": {
        "name": "Présence chat",
        "device_class": BinarySensorDeviceClass.OCCUPANCY,
    },
    "cat_near": {
        "name": "Présence chat",
        "device_class": BinarySensorDeviceClass.OCCUPANCY,
    },
    "103": {
        "name": "Bac à déchets plein",
        "device_class": BinarySensorDeviceClass.PROBLEM,
        "pet_ro_only": True,
    },
    # Fire / Smoke / Gas / CO / Security / Radar
    "gas_sensor_state": {
        "name": "Fuite de gaz",
        "device_class": BinarySensorDeviceClass.GAS,
    },
    "rqbj": {
        "name": "Fuite de gaz",
        "device_class": BinarySensorDeviceClass.GAS,
    },
    "co_state": {
        "name": "Monoxyde de carbone (CO)",
        "device_class": BinarySensorDeviceClass.CO,
    },
    "cobj": {
        "name": "Monoxyde de carbone (CO)",
        "device_class": BinarySensorDeviceClass.CO,
    },
    "smoke_sensor_status": {
        "name": "Fumée / Incendie",
        "device_class": BinarySensorDeviceClass.SMOKE,
    },
    "alarm_state": {
        "name": "Alarme active",
        "device_class": BinarySensorDeviceClass.SAFETY,
    },
    "tamper_alarm": {
        "name": "Alerte sabotage",
        "device_class": BinarySensorDeviceClass.TAMPER,
    },
    "human_motion_state": {
        "name": "Présence radar",
        "device_class": BinarySensorDeviceClass.OCCUPANCY,
    },
    # Smart Locks
    "door_opened": {
        "name": "Porte ouverte",
        "device_class": BinarySensorDeviceClass.DOOR,
    },
    "lock_motor_state": {
        "name": "Serrure déverrouillée",
        "device_class": BinarySensorDeviceClass.LOCK,
    },
    # Irrigation & EV
    "water_shortage": {
        "name": "Manque d'eau",
        "device_class": BinarySensorDeviceClass.PROBLEM,
    },
    "connection_state": {
        "name": "Câble EV branché",
        "device_class": BinarySensorDeviceClass.PLUG,
    },
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Tuya OEM binary sensors."""
    coordinator: TuyaOEMDataCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    brand_name: str = hass.data[DOMAIN][entry.entry_id]["brand_name"]

    entities: list[BinarySensorEntity] = []
    for dev_id, dev_data in coordinator.data.items():
        # 1. Systematic Connectivity (Online / Offline) sensor for every device
        entities.append(TuyaOEMOnlineSensor(coordinator, dev_id, brand_name))

        # 2. Dynamic sensors from DPs (Motion, Door, Smoke, Moisture, Pet, Gas, CO, Radar, Lock)
        dps = dev_data.get("dps_status", {})
        dev_type = classify_device(dev_data)
        schema_specs = (dev_data.get("caps") or {}).get("schema_specs") or {}
        seen_codes: set[str] = set()

        for code, conf in BINARY_SENSOR_TYPES.items():
            if code in dps:
                # Disambiguation: ignore '115' unless it's a camera
                if code == "115" and dev_type != "camera":
                    continue
                if conf.get("pet_ro_only"):
                    if dev_type != "pet":
                        continue
                    spec = schema_specs.get(code)
                    if not spec or spec.writable:
                        continue
                entities.append(TuyaOEMBinarySensor(coordinator, dev_id, code, conf, brand_name))
                seen_codes.add(code)

        # Dynamic fallback: expose any remaining read-only bool DP from schema_specs
        for code, spec in schema_specs.items():
            if spec.writable or spec.dp_type != "bool":
                continue
            dp_key = spec.dp_id if spec.dp_id in dps else spec.code
            if dp_key not in dps or dp_key in seen_codes or spec.code in seen_codes or spec.dp_id in seen_codes:
                continue
            entities.append(
                TuyaOEMBinarySensor(
                    coordinator,
                    dev_id,
                    dp_key,
                    {"name": spec.name, "device_class": None},
                    brand_name,
                )
            )
            seen_codes.add(dp_key)
            seen_codes.add(spec.code)
            seen_codes.add(spec.dp_id)

    async_add_entities(entities)


class TuyaOEMOnlineSensor(CoordinatorEntity[TuyaOEMDataCoordinator], BinarySensorEntity):
    """Binary sensor representing whether the Tuya device is online."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(
        self,
        coordinator: TuyaOEMDataCoordinator,
        device_id: str,
        brand_name: str,
    ) -> None:
        """Initialize connectivity sensor."""
        super().__init__(coordinator)
        self.device_id = device_id
        self.brand_name = brand_name

        dev = coordinator.data.get(device_id, {})
        base_name = dev.get("name") or dev.get("custom_name") or f"Appareil {device_id[:6]}"

        self._attr_name = f"{base_name} Connectivité"
        self._attr_unique_id = f"{device_id}_online"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=base_name,
            manufacturer=f"Tuya ({brand_name})",
            model=dev.get("product_name") or dev.get("model") or "Tuya OEM Device",
        )

    @property
    def is_on(self) -> bool:
        """Return True if device is online."""
        dev = self.coordinator.data.get(self.device_id, {})
        return bool(dev.get("online", True))

    @property
    def entity_picture(self) -> str | None:
        """Return product photo from Tuya."""
        dev = self.coordinator.data.get(self.device_id, {})
        return dev.get("icon_url") or None


class TuyaOEMBinarySensor(CoordinatorEntity[TuyaOEMDataCoordinator], BinarySensorEntity):
    """Representation of a Tuya OEM Binary Sensor."""

    def __init__(
        self,
        coordinator: TuyaOEMDataCoordinator,
        device_id: str,
        dp_code: str,
        conf: dict[str, Any],
        brand_name: str,
    ) -> None:
        """Initialize binary sensor."""
        super().__init__(coordinator)
        self.device_id = device_id
        self.dp_code = dp_code
        self.brand_name = brand_name

        dev = coordinator.data.get(device_id, {})
        base_name = dev.get("name") or dev.get("custom_name") or f"Capteur {device_id[:6]}"

        self._attr_name = f"{base_name} {conf['name']}"
        self._attr_unique_id = f"{device_id}_{dp_code}"
        self._attr_device_class = conf.get("device_class")

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=base_name,
            manufacturer=f"Tuya ({brand_name})",
            model=dev.get("product_name") or dev.get("model") or "Tuya OEM Detector",
        )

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

    @property
    def is_on(self) -> bool:
        """Return true if binary sensor is triggered."""
        dps = self.coordinator.data.get(self.device_id, {}).get("dps_status", {})
        val = dps.get(self.dp_code)
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.lower() in ("alarm", "true", "1", "pir", "open", "motion")
        return bool(val)
