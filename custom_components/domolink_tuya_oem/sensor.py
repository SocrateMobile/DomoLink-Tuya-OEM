"""Sensor platform for DomoLink Tuya OEM."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
    CONCENTRATION_MILLIGRAMS_PER_CUBIC_METER,
    CONCENTRATION_PARTS_PER_MILLION,
    LIGHT_LUX,
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfMass,
    UnitOfPower,
    UnitOfPressure,
    UnitOfSoundPressure,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TuyaOEMDataCoordinator
from .dp_registry import classify_device

_LOGGER = logging.getLogger(__name__)

SENSOR_TYPES = {
    "cur_power": {
        "name": "Puissance",
        "device_class": SensorDeviceClass.POWER,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfPower.WATT,
        "scale": 0.1,
    },
    "18": {
        "name": "Puissance",
        "device_class": SensorDeviceClass.POWER,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfPower.WATT,
        "scale": 0.1,
    },
    "cur_current": {
        "name": "Courant",
        "device_class": SensorDeviceClass.CURRENT,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfElectricCurrent.MILLIAMPERE,
        "scale": 1.0,
    },
    "19": {
        "name": "Courant",
        "device_class": SensorDeviceClass.CURRENT,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfElectricCurrent.MILLIAMPERE,
        "scale": 1.0,
    },
    "cur_voltage": {
        "name": "Tension",
        "device_class": SensorDeviceClass.VOLTAGE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfElectricPotential.VOLT,
        "scale": 0.1,
    },
    "20": {
        "name": "Tension",
        "device_class": SensorDeviceClass.VOLTAGE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfElectricPotential.VOLT,
        "scale": 0.1,
    },
    "add_ele": {
        "name": "Énergie consommée",
        "device_class": SensorDeviceClass.ENERGY,
        "state_class": SensorStateClass.TOTAL_INCREASING,
        "unit": UnitOfEnergy.KILO_WATT_HOUR,
        "scale": 0.01,
    },
    "17": {
        "name": "Énergie consommée",
        "device_class": SensorDeviceClass.ENERGY,
        "state_class": SensorStateClass.TOTAL_INCREASING,
        "unit": UnitOfEnergy.KILO_WATT_HOUR,
        "scale": 0.01,
    },
    "battery_percentage": {
        "name": "Batterie",
        "device_class": SensorDeviceClass.BATTERY,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": PERCENTAGE,
        "scale": 1.0,
    },
    "battery": {
        "name": "Batterie",
        "device_class": SensorDeviceClass.BATTERY,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": PERCENTAGE,
        "scale": 1.0,
    },
    "va_temperature": {
        "name": "Température",
        "device_class": SensorDeviceClass.TEMPERATURE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfTemperature.CELSIUS,
        "scale": 0.1,
    },
    "temp_current": {
        "name": "Température",
        "device_class": SensorDeviceClass.TEMPERATURE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfTemperature.CELSIUS,
        "scale": 0.1,
    },
    "va_humidity": {
        "name": "Humidité",
        "device_class": SensorDeviceClass.HUMIDITY,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": PERCENTAGE,
        "scale": 1.0,
    },
    "humidity_value": {
        "name": "Humidité",
        "device_class": SensorDeviceClass.HUMIDITY,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": PERCENTAGE,
        "scale": 1.0,
    },
    "bright_value": {
        "name": "Luminosité ambiante",
        "device_class": SensorDeviceClass.ILLUMINANCE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": LIGHT_LUX,
        "scale": 1.0,
    },
    # Pet / Self-cleaning Cat Litter Box sensors (Amicura 65L / Cura / Tuya msp)
    "cat_weight": {
        "name": "Poids du chat",
        "device_class": SensorDeviceClass.WEIGHT,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfMass.KILOGRAMS,
        "scale": 1.0,
        "icon": "mdi:scale",
    },
    "6": {
        "name": "Poids du chat",
        "device_class": SensorDeviceClass.WEIGHT,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfMass.KILOGRAMS,
        "scale": 1.0,
        "icon": "mdi:scale",
        "pet_only": True,
    },
    "excretion_times_day": {
        "name": "Passages du jour",
        "state_class": SensorStateClass.TOTAL_INCREASING,
        "unit": None,
        "scale": 1.0,
        "icon": "mdi:counter",
    },
    "7": {
        "name": "Passages du jour",
        "state_class": SensorStateClass.TOTAL_INCREASING,
        "unit": None,
        "scale": 1.0,
        "icon": "mdi:counter",
        "pet_only": True,
    },
    "excretion_time_day": {
        "name": "Durée dernier passage",
        "device_class": SensorDeviceClass.DURATION,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfTime.SECONDS,
        "scale": 1.0,
        "icon": "mdi:timer-sand",
    },
    "8": {
        "name": "Durée dernier passage",
        "device_class": SensorDeviceClass.DURATION,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfTime.SECONDS,
        "scale": 1.0,
        "icon": "mdi:timer-sand",
        "pet_only": True,
    },
    "status": {
        "name": "Statut",
        "unit": None,
        "scale": 1.0,
        "is_text": True,
        "icon": "mdi:cat",
        "pet_only": True,
    },
    "24": {
        "name": "Statut",
        "unit": None,
        "scale": 1.0,
        "is_text": True,
        "icon": "mdi:cat",
        "pet_only": True,
    },
    "fault": {
        "name": "Alerte / Défaut",
        "unit": None,
        "scale": 1.0,
        "is_text": True,
        "entity_category": EntityCategory.DIAGNOSTIC,
        "icon": "mdi:alert-circle-outline",
        "pet_only": True,
    },
    "22": {
        "name": "Alerte / Défaut",
        "unit": None,
        "scale": 1.0,
        "is_text": True,
        "entity_category": EntityCategory.DIAGNOSTIC,
        "icon": "mdi:alert-circle-outline",
        "pet_only": True,
    },
    # Pool & Water Quality sensors (Solar Floating Monitor, pH, ORP, TDS, EC, Chlorine, Salinity)
    "ph": {
        "name": "pH Eau",
        "device_class": SensorDeviceClass.PH,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": None,
        "scale": 1.0,
        "icon": "mdi:ph",
    },
    "orp": {
        "name": "ORP (Redox)",
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": "mV",
        "scale": 1.0,
        "icon": "mdi:flash-outline",
    },
    "tds": {
        "name": "TDS",
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": CONCENTRATION_PARTS_PER_MILLION,
        "scale": 1.0,
        "icon": "mdi:water-opacity",
    },
    "ec": {
        "name": "Conductivité (EC)",
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": "µS/cm",
        "scale": 1.0,
        "icon": "mdi:water-check",
    },
    "salinity": {
        "name": "Salinité",
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": CONCENTRATION_PARTS_PER_MILLION,
        "scale": 1.0,
        "icon": "mdi:shaker-outline",
    },
    "cl": {
        "name": "Chlore",
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": "mg/L",
        "scale": 1.0,
        "icon": "mdi:pool",
    },
    "chlorine": {
        "name": "Chlore",
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": "mg/L",
        "scale": 1.0,
        "icon": "mdi:pool",
    },
    "free_chlorine": {
        "name": "Chlore libre",
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": "mg/L",
        "scale": 1.0,
        "icon": "mdi:pool",
    },
    "water_temp": {
        "name": "Température eau",
        "device_class": SensorDeviceClass.TEMPERATURE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfTemperature.CELSIUS,
        "scale": 0.1,
    },
    # Air Quality & Weather sensors
    "co2_value": {
        "name": "CO2",
        "device_class": SensorDeviceClass.CO2,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": CONCENTRATION_PARTS_PER_MILLION,
        "scale": 1.0,
    },
    "co2": {
        "name": "CO2",
        "device_class": SensorDeviceClass.CO2,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": CONCENTRATION_PARTS_PER_MILLION,
        "scale": 1.0,
    },
    "pm25_value": {
        "name": "Particules PM2.5",
        "device_class": SensorDeviceClass.PM25,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        "scale": 1.0,
    },
    "pm25": {
        "name": "Particules PM2.5",
        "device_class": SensorDeviceClass.PM25,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        "scale": 1.0,
    },
    "pm10_value": {
        "name": "Particules PM10",
        "device_class": SensorDeviceClass.PM10,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        "scale": 1.0,
    },
    "voc_value": {
        "name": "COV (TVOC)",
        "device_class": SensorDeviceClass.VOLATILE_ORGANIC_COMPOUNDS_PARTS,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": CONCENTRATION_PARTS_PER_MILLION,
        "scale": 1.0,
    },
    "ch2o_value": {
        "name": "Formaldéhyde (HCHO)",
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": CONCENTRATION_MILLIGRAMS_PER_CUBIC_METER,
        "scale": 1.0,
        "icon": "mdi:molecule",
    },
    "atm_pressure": {
        "name": "Pression atmosphérique",
        "device_class": SensorDeviceClass.ATMOSPHERIC_PRESSURE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfPressure.HPA,
        "scale": 1.0,
    },
    "noise": {
        "name": "Niveau sonore",
        "device_class": SensorDeviceClass.SOUND_PRESSURE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfSoundPressure.DECIBEL,
        "scale": 1.0,
    },
    "soil_moisture": {
        "name": "Humidité du sol",
        "device_class": SensorDeviceClass.MOISTURE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": PERCENTAGE,
        "scale": 1.0,
    },
    "illuminance_value": {
        "name": "Luminosité ambiante",
        "device_class": SensorDeviceClass.ILLUMINANCE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": LIGHT_LUX,
        "scale": 1.0,
    },
    # Radar mmWave
    "target_dis_closest": {
        "name": "Distance cible",
        "device_class": SensorDeviceClass.DISTANCE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfLength.METERS,
        "scale": 1.0,
        "icon": "mdi:radar",
    },
    # Irrigation
    "water_total": {
        "name": "Volume d'eau total",
        "device_class": SensorDeviceClass.WATER,
        "state_class": SensorStateClass.TOTAL_INCREASING,
        "unit": UnitOfVolume.LITERS,
        "scale": 1.0,
    },
    "flow_rate": {
        "name": "Débit d'eau",
        "device_class": SensorDeviceClass.VOLUME_FLOW_RATE,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
        "scale": 1.0,
    },
    # Smart Locks
    "residual_electricity": {
        "name": "Batterie serrure",
        "device_class": SensorDeviceClass.BATTERY,
        "state_class": SensorStateClass.MEASUREMENT,
        "unit": PERCENTAGE,
        "scale": 1.0,
    },
    # EV Chargers & Vehicles
    "energy_once": {
        "name": "Énergie session",
        "device_class": SensorDeviceClass.ENERGY,
        "state_class": SensorStateClass.TOTAL_INCREASING,
        "unit": UnitOfEnergy.KILO_WATT_HOUR,
        "scale": 0.01,
    },
    "charge_state": {
        "name": "Statut charge EV",
        "unit": None,
        "scale": 1.0,
        "is_text": True,
        "icon": "mdi:ev-station",
    },
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Tuya OEM sensors."""
    coordinator: TuyaOEMDataCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    brand_name: str = hass.data[DOMAIN][entry.entry_id]["brand_name"]

    entities: list[TuyaOEMSensor] = []
    for dev_id, dev_data in coordinator.data.items():
        dev_type = classify_device(dev_data)
        dps = dev_data.get("dps_status", {})

        created_codes: set[str] = set()
        for code, conf in SENSOR_TYPES.items():
            if conf.get("pet_only") and dev_type != "pet":
                continue
            if code in dps:
                val = dps[code]
                # Special disambiguation: if code is "20", it is voltage ONLY on switches/plugs with int value
                if code == "20" and (dev_type == "light" or isinstance(val, bool)):
                    continue
                # If code is "bright_value" on a light, it's a dimmer attribute, not an illuminance sensor!
                if code == "bright_value" and dev_type == "light":
                    continue
                # Skip numeric "24" if it's a light (colour_data)
                if code == "24" and dev_type == "light":
                    continue

                entities.append(TuyaOEMSensor(coordinator, dev_id, code, conf, brand_name))
                created_codes.add(str(code))

        # Numeric DPs on temperature/humidity sensors (e.g. Konyks Termo / wsdcg: 1=temp, 2=humidity, 4=battery)
        if dev_type == "sensor":
            numeric_sensor_map = {
                "1": {
                    "name": "Température",
                    "device_class": SensorDeviceClass.TEMPERATURE,
                    "state_class": SensorStateClass.MEASUREMENT,
                    "unit": UnitOfTemperature.CELSIUS,
                    "scale": 0.1,
                },
                "2": {
                    "name": "Humidité",
                    "device_class": SensorDeviceClass.HUMIDITY,
                    "state_class": SensorStateClass.MEASUREMENT,
                    "unit": PERCENTAGE,
                    "scale": 1.0,
                },
                "4": {
                    "name": "Batterie",
                    "device_class": SensorDeviceClass.BATTERY,
                    "state_class": SensorStateClass.MEASUREMENT,
                    "unit": PERCENTAGE,
                    "scale": 1.0,
                },
            }
            for num_code, num_conf in numeric_sensor_map.items():
                if num_code in dps and isinstance(dps[num_code], (int, float)) and not isinstance(dps[num_code], bool):
                    # Avoid duplicating if semantic equivalent already present
                    if num_code == "1" and ("va_temperature" in dps or "temp_current" in dps):
                        continue
                    if num_code == "2" and ("va_humidity" in dps or "humidity_value" in dps):
                        continue
                    if num_code == "4" and ("battery_percentage" in dps or "battery" in dps):
                        continue
                    entities.append(TuyaOEMSensor(coordinator, dev_id, num_code, num_conf, brand_name))
                    created_codes.add(num_code)

        # Dynamic schema-driven read-only sensors (e.g. cat weight, litter bin level, usage count, etc.)
        caps = dev_data.get("caps") or {}
        schema_specs = caps.get("schema_specs") or {}
        dp_names = dev_data.get("dp_names") or {}
        for spec_id, spec in schema_specs.items():
            if getattr(spec, "writable", True):
                continue
            dp_type = getattr(spec, "dp_type", "string")
            if dp_type not in ("value", "enum", "string"):
                continue
            dp_key = str(getattr(spec, "dp_id", spec_id))
            spec_code = str(getattr(spec, "code", dp_key))
            if dp_key in created_codes or spec_code in created_codes:
                continue
            scale_pow = int(getattr(spec, "scale", 0) or 0)
            scale_factor = (1.0 / (10**scale_pow)) if scale_pow > 0 else 1.0
            label = dp_names.get(spec_code) or dp_names.get(dp_key) or getattr(spec, "name", None) or spec_code
            dyn_conf = {
                "name": str(label),
                "device_class": None,
                "state_class": SensorStateClass.MEASUREMENT if dp_type == "value" else None,
                "unit": getattr(spec, "unit", None) or None,
                "scale": scale_factor,
            }
            entities.append(TuyaOEMSensor(coordinator, dev_id, dp_key, dyn_conf, brand_name))
            created_codes.add(dp_key)

    async_add_entities(entities)


class TuyaOEMSensor(CoordinatorEntity[TuyaOEMDataCoordinator], SensorEntity):
    """Representation of a Tuya OEM Sensor."""

    def __init__(
        self,
        coordinator: TuyaOEMDataCoordinator,
        device_id: str,
        dp_code: str,
        conf: dict[str, Any],
        brand_name: str,
    ) -> None:
        """Initialize sensor."""
        super().__init__(coordinator)
        self.device_id = device_id
        self.dp_code = dp_code
        self.scale = conf["scale"]
        self.brand_name = brand_name
        self._is_text = bool(conf.get("is_text", False))

        dev = coordinator.data.get(device_id, {})
        base_name = dev.get("name") or dev.get("custom_name") or f"Appareil {device_id[:6]}"

        self._attr_name = f"{base_name} {conf['name']}"
        self._attr_unique_id = f"{device_id}_{dp_code}"
        self._attr_device_class = conf.get("device_class")
        self._attr_state_class = conf.get("state_class")
        self._attr_native_unit_of_measurement = conf.get("unit")
        if conf.get("icon"):
            self._attr_icon = conf["icon"]
        if conf.get("entity_category"):
            self._attr_entity_category = conf["entity_category"]

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=base_name,
            manufacturer=f"Tuya ({brand_name})",
            model=dev.get("product_name") or dev.get("model") or "Tuya OEM Sensor",
        )

    @property
    def available(self) -> bool:
        """Return True if device is available / online."""
        dev = self.coordinator.data.get(self.device_id, {})
        return bool(dev.get("online", True))

    @property
    def entity_picture(self) -> str | None:
        """Return product photo from Tuya."""
        dev = self.coordinator.data.get(self.device_id, {})
        return dev.get("icon_url") or None

    @property
    def native_value(self) -> float | int | str | None:
        """Return raw scaled sensor value."""
        dev = self.coordinator.data.get(self.device_id, {})
        dps = dev.get("dps_status", {})
        raw = dps.get(self.dp_code)
        if raw is None:
            return None
        if self._is_text:
            return str(raw)
        try:
            val = float(raw)
            # Automatic scale adjustment for temperature if not scaled
            if self._attr_device_class == SensorDeviceClass.TEMPERATURE:
                if val > 100:
                    val = val / 10.0
                return round(val, 1)

            # Automatic g -> kg scaling for cat weight (respecting schema if present)
            if self._attr_device_class == SensorDeviceClass.WEIGHT:
                schema_specs = (dev.get("caps") or {}).get("schema_specs") or {}
                spec = schema_specs.get(self.dp_code)
                if spec and spec.scale > 0:
                    val = val / (10**spec.scale)
                elif val > 500:
                    val = val / 1000.0
                elif val > 50:
                    val = val / 100.0
                return round(val, 2)

            # Automatic pH / Chlorine / Distance scaling when schema scale is absent
            schema_specs = (dev.get("caps") or {}).get("schema_specs") or {}
            spec = schema_specs.get(self.dp_code)
            if spec and spec.scale > 0:
                return round(val / (10**spec.scale), spec.scale)

            if self._attr_device_class == SensorDeviceClass.PH and val > 20:
                return round(val / 100.0, 2)
            if self.dp_code in ("cl", "chlorine", "free_chlorine") and val > 20:
                return round(val / 10.0, 2)
            if self._attr_device_class == SensorDeviceClass.DISTANCE and val > 20:
                return round(val / 100.0, 2)

            return round(val * self.scale, 2)
        except (ValueError, TypeError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return device state attributes including control path and LAN metrics."""
        dev = self.coordinator.data.get(self.device_id, {})
        is_lan = self.device_id in self.coordinator.local_devices and self.coordinator.local_devices[self.device_id].is_connected
        lan_info = self.coordinator.lan_resolver.get_device_lan_info(self.device_id) if getattr(self.coordinator, "lan_resolver", None) else {}
        attrs: dict[str, Any] = {
            "control_path": "local" if is_lan else "cloud",
            "lan_ip": lan_info.get("ip") or dev.get("ip"),
            "protocol_version": lan_info.get("version") or dev.get("protocol_version"),
        }
        if dev.get("room_name"):
            attrs["room"] = dev.get("room_name")
        return attrs
