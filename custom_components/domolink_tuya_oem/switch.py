"""Switch platform for DomoLink Tuya OEM."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import async_sync_sidebar_panel
from .const import CONF_SHOW_SIDEBAR_PANEL, DEFAULT_SHOW_SIDEBAR_PANEL, DOMAIN, VERSION
from .coordinator import TuyaOEMDataCoordinator
from .dp_registry import classify_device

_LOGGER = logging.getLogger(__name__)

SWITCH_DP_CODES = [
    "switch",
    "switch_1",
    "switch_2",
    "switch_3",
    "switch_4",
    "switch_5",
    "switch_6",
    "switch_7",
    "switch_8",
    "switch_usb1",
    "switch_usb2",
    "switch_usb3",
    "switch_usb4",
    "usb_switch",
    "power",
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
]

# Camera toggle switches
CAMERA_SWITCH_DPS = {
    "105": {"name": "Mode privé", "icon": "mdi:eye-off"},
    "basic_private": {"name": "Mode privé", "icon": "mdi:eye-off"},
    "134": {"name": "Détection mouvement", "icon": "mdi:motion-sensor"},
    "motion_switch": {"name": "Détection mouvement", "icon": "mdi:motion-sensor"},
    "159": {"name": "Sirène", "icon": "mdi:alarm-bell"},
    "siren_switch": {"name": "Sirène", "icon": "mdi:alarm-bell"},
}

# Pet / Self-cleaning Cat Litter Box toggle switches (Amicura 65L / Cura / Tuya msp)
PET_SWITCH_DPS = {
    "auto_clean": {"name": "Nettoyage automatique", "icon": "mdi:autorenew"},
    "4": {"name": "Nettoyage automatique", "icon": "mdi:autorenew"},
    "manual_clean": {"name": "Nettoyage manuel", "icon": "mdi:broom"},
    "clean": {"name": "Nettoyage manuel", "icon": "mdi:broom"},
    "9": {"name": "Nettoyage manuel", "icon": "mdi:broom"},
    "pour_sand": {"name": "Vidange complète", "icon": "mdi:delete-empty"},
    "empty": {"name": "Vidange complète", "icon": "mdi:delete-empty"},
    "empty_cat_litter": {"name": "Vidange complète", "icon": "mdi:delete-empty"},
    "101": {"name": "Vidange complète", "icon": "mdi:delete-empty"},
    "smooth_sand": {"name": "Lissage litière", "icon": "mdi:waves"},
    "level": {"name": "Lissage litière", "icon": "mdi:waves"},
    "102": {"name": "Lissage litière", "icon": "mdi:waves"},
    "deodorization": {"name": "Désodorisation / UV", "icon": "mdi:air-purifier"},
    "deodorize": {"name": "Désodorisation / UV", "icon": "mdi:air-purifier"},
    "uv": {"name": "Désodorisation / UV", "icon": "mdi:air-purifier"},
    "17": {"name": "Désodorisation / UV", "icon": "mdi:air-purifier"},
    "1": {"name": "Désodorisation / UV", "icon": "mdi:air-purifier"},
    "child_lock": {"name": "Verrouillage enfant", "icon": "mdi:lock"},
    "103": {"name": "Verrouillage enfant", "icon": "mdi:lock"},
    "light": {"name": "Veilleuse", "icon": "mdi:lightbulb-outline"},
    "16": {"name": "Veilleuse", "icon": "mdi:lightbulb-outline"},
    "sleep": {"name": "Mode nuit", "icon": "mdi:weather-night"},
    "quiet_mode": {"name": "Mode nuit", "icon": "mdi:weather-night"},
    "do_not_disturb": {"name": "Mode nuit", "icon": "mdi:weather-night"},
    "kitten_mode": {"name": "Mode chaton", "icon": "mdi:cat"},
}

UNIVERSAL_DEVICE_SWITCH_DPS = {
    "switch": {"name": "Alimentation", "icon": "mdi:power"},
    "1": {"name": "Alimentation", "icon": "mdi:power"},
    "switch_1": {"name": "Vanne / Canal 1", "icon": "mdi:water-pump"},
    "power": {"name": "Alimentation", "icon": "mdi:power"},
    "hood_light": {"name": "Éclairage hotte", "icon": "mdi:lightbulb"},
    "light": {"name": "Éclairage", "icon": "mdi:lightbulb-outline"},
    "ionizer": {"name": "Ioniseur", "icon": "mdi:air-purifier"},
    "anion": {"name": "Ioniseur", "icon": "mdi:air-purifier"},
    "uv": {"name": "Stérilisation UV", "icon": "mdi:sun-wireless"},
    "child_lock": {"name": "Verrouillage enfant", "icon": "mdi:lock"},
    "weather_delay": {"name": "Report météo", "icon": "mdi:weather-rainy"},
    "charge_switch": {"name": "Charge EV", "icon": "mdi:ev-station"},
    "rfid_switch": {"name": "Badge RFID", "icon": "mdi:card-account-details"},
    "auto_lock": {"name": "Verrouillage auto", "icon": "mdi:lock-clock"},
    "mute": {"name": "Mode silencieux", "icon": "mdi:volume-off"},
    "sleep": {"name": "Mode nuit", "icon": "mdi:weather-night"},
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Tuya OEM switches."""
    coordinator: TuyaOEMDataCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    brand_name: str = hass.data[DOMAIN][entry.entry_id]["brand_name"]

    entities: list[SwitchEntity] = [DomoLinkTuyaSidebarSwitch(entry, brand_name)]
    for dev_id, dev_data in coordinator.data.items():
        dev_type = classify_device(dev_data)
        dps = dev_data.get("dps_status", {})
        dp_names = dev_data.get("dp_names") or {}

        # 1. Lights are managed by light.py
        if dev_type == "light":
            continue

        # 2. Camera special toggle switches
        if dev_type == "camera":
            for cam_dp, conf in CAMERA_SWITCH_DPS.items():
                if cam_dp in dps:
                    entities.append(
                        TuyaOEMSwitch(
                            coordinator,
                            dev_id,
                            cam_dp,
                            brand_name,
                            custom_name=conf["name"],
                            custom_icon=conf["icon"],
                        )
                    )
            continue

        # 2b. Pet / Cat Litter Box toggle switches
        if dev_type == "pet":
            schema_specs = (dev_data.get("caps") or {}).get("schema_specs") or {}
            seen_pet_dps: set[str] = set()
            for pet_dp, conf in PET_SWITCH_DPS.items():
                if pet_dp in dps and isinstance(dps.get(pet_dp), bool):
                    spec = schema_specs.get(pet_dp)
                    if spec and not spec.writable:
                        continue
                    c_name = dp_names.get(pet_dp) or conf["name"]
                    entities.append(
                        TuyaOEMSwitch(
                            coordinator,
                            dev_id,
                            pet_dp,
                            brand_name,
                            custom_name=c_name,
                            custom_icon=conf["icon"],
                            device_class=SwitchDeviceClass.SWITCH,
                        )
                    )
                    seen_pet_dps.add(pet_dp)
            for spec_id, spec in schema_specs.items():
                if getattr(spec, "dp_type", None) == "bool" and getattr(spec, "writable", False):
                    dp_key = str(getattr(spec, "dp_id", spec_id))
                    if dp_key not in seen_pet_dps and getattr(spec, "code", "") not in seen_pet_dps and dp_key in dps:
                        entities.append(
                            TuyaOEMSwitch(
                                coordinator,
                                dev_id,
                                dp_key,
                                brand_name,
                                custom_name=dp_names.get(dp_key) or getattr(spec, "name", dp_key),
                                device_class=SwitchDeviceClass.SWITCH,
                            )
                        )
                        seen_pet_dps.add(dp_key)
            continue

        # 2c. Universal devices (irrigation, lock, appliance, ev, security, climate)
        if dev_type in ("irrigation", "lock", "appliance", "ev", "security", "climate"):
            schema_specs = (dev_data.get("caps") or {}).get("schema_specs") or {}
            seen_dps: set[str] = set()
            for dp_code, conf in UNIVERSAL_DEVICE_SWITCH_DPS.items():
                if dp_code in dps and isinstance(dps.get(dp_code), bool):
                    spec = schema_specs.get(dp_code)
                    if spec and not spec.writable:
                        continue
                    c_name = dp_names.get(dp_code) or conf["name"]
                    entities.append(
                        TuyaOEMSwitch(
                            coordinator,
                            dev_id,
                            dp_code,
                            brand_name,
                            custom_name=c_name,
                            custom_icon=conf["icon"],
                            device_class=SwitchDeviceClass.SWITCH,
                        )
                    )
                    seen_dps.add(dp_code)
            for spec_id, spec in schema_specs.items():
                if getattr(spec, "dp_type", None) == "bool" and getattr(spec, "writable", False):
                    dp_key = str(getattr(spec, "dp_id", spec_id))
                    if dp_key not in seen_dps and getattr(spec, "code", "") not in seen_dps and dp_key in dps:
                        entities.append(
                            TuyaOEMSwitch(
                                coordinator,
                                dev_id,
                                dp_key,
                                brand_name,
                                custom_name=dp_names.get(dp_key) or getattr(spec, "name", dp_key),
                                device_class=SwitchDeviceClass.SWITCH,
                            )
                        )
                        seen_dps.add(dp_key)
            continue

        # 3. Standard switches & sockets
        device_entities: list[TuyaOEMSwitch] = []
        created_dp_codes: set[str] = set()
        for code in SWITCH_DP_CODES:
            if code in dps:
                # If code is '20' on switch, it's voltage not a switch!
                val = dps.get(code)
                if isinstance(val, bool):
                    c_name = dp_names.get(code)
                    device_entities.append(
                        TuyaOEMSwitch(coordinator, dev_id, code, brand_name, custom_name=c_name)
                    )
                    created_dp_codes.add(str(code))

        # 4. Dynamic schema-driven writable boolean switches (litter box, heaters, locks, etc.)
        caps = dev_data.get("caps") or {}
        schema_specs = caps.get("schema_specs") or {}
        for spec_id, spec in schema_specs.items():
            if getattr(spec, "dp_type", None) != "bool" or not getattr(spec, "writable", False):
                continue
            dp_key = str(getattr(spec, "dp_id", spec_id))
            if dp_key in created_dp_codes or getattr(spec, "code", "") in created_dp_codes:
                continue
            label = dp_names.get(getattr(spec, "code", "")) or dp_names.get(dp_key) or getattr(spec, "name", None) or getattr(spec, "code", dp_key)
            device_entities.append(
                TuyaOEMSwitch(coordinator, dev_id, dp_key, brand_name, custom_name=str(label))
            )
            created_dp_codes.add(dp_key)

        # Fallback: if device is not a light, not a camera, and had no standard switch DPs, create a primary switch
        if not device_entities and dev_type == "switch":
            fallback_code = "1" if "1" in dps else "switch"
            device_entities.append(
                TuyaOEMSwitch(coordinator, dev_id, fallback_code, brand_name)
            )

        entities.extend(device_entities)

    async_add_entities(entities)


class DomoLinkTuyaSidebarSwitch(SwitchEntity):
    """Switch to show or hide the DomoLink Tuya sidebar panel."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:dock-left"
    _attr_name = "Panneau Barre Latérale"

    def __init__(self, entry: ConfigEntry, brand_name: str) -> None:
        """Initialize sidebar panel switch."""
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_show_sidebar_panel"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"DomoLink Tuya ({brand_name})",
            manufacturer="SocrateMobile",
            model="DomoLink Tuya OEM Hub",
            sw_version=VERSION,
        )

    @property
    def is_on(self) -> bool:
        """Return True if the sidebar panel is enabled."""
        return bool(
            self._entry.options.get(
                CONF_SHOW_SIDEBAR_PANEL,
                self._entry.data.get(CONF_SHOW_SIDEBAR_PANEL, DEFAULT_SHOW_SIDEBAR_PANEL),
            )
        )

    async def _async_set_sidebar(self, enabled: bool) -> None:
        new_options = {**self._entry.options, CONF_SHOW_SIDEBAR_PANEL: enabled}
        self.hass.config_entries.async_update_entry(self._entry, options=new_options)
        async_sync_sidebar_panel(self.hass, self._entry)
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Show the sidebar panel."""
        await self._async_set_sidebar(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Hide the sidebar panel."""
        await self._async_set_sidebar(False)


class TuyaOEMSwitch(CoordinatorEntity[TuyaOEMDataCoordinator], SwitchEntity):
    """Representation of a Tuya OEM Switch."""

    def __init__(
        self,
        coordinator: TuyaOEMDataCoordinator,
        device_id: str,
        dp_code: str,
        brand_name: str,
        custom_name: str | None = None,
        custom_icon: str | None = None,
        device_class: SwitchDeviceClass | None = None,
    ) -> None:
        """Initialize switch."""
        super().__init__(coordinator)
        self.device_id = device_id
        self.dp_code = str(dp_code)
        self.brand_name = brand_name
        self._custom_icon = custom_icon

        dev = coordinator.data.get(device_id, {})
        base_name = dev.get("name") or dev.get("custom_name") or f"Appareil {device_id[:6]}"

        if custom_name:
            self._attr_name = f"{base_name} {custom_name}"
        elif self.dp_code in ("switch", "power", "1"):
            self._attr_name = base_name
        else:
            suffix = self.dp_code.replace("switch_", "Prise ").replace("switch_usb", "USB ")
            if suffix.isdigit():
                suffix = f"Canal {suffix}"
            self._attr_name = f"{base_name} {suffix}"

        self._attr_unique_id = f"{device_id}_{dp_code}"
        if device_class is not None:
            self._attr_device_class = device_class
        else:
            self._attr_device_class = SwitchDeviceClass.OUTLET if "switch" in self.dp_code or self.dp_code.isdigit() else SwitchDeviceClass.SWITCH
        if self._custom_icon:
            self._attr_icon = self._custom_icon

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=base_name,
            manufacturer=f"Tuya ({brand_name})",
            model=dev.get("product_name") or dev.get("model") or "Tuya OEM Switch",
        )

    @property
    def available(self) -> bool:
        """Return True if device is available / online."""
        dev = self.coordinator.data.get(self.device_id, {})
        return bool(dev.get("online", True))

    @property
    def entity_picture(self) -> str | None:
        """Return official product picture from Tuya."""
        dev = self.coordinator.data.get(self.device_id, {})
        return dev.get("icon_url") or None

    @property
    def is_on(self) -> bool:
        """Return true if switch is on."""
        dev = self.coordinator.data.get(self.device_id, {})
        dps = dev.get("dps_status", {})
        return bool(dps.get(self.dp_code, False))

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

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on switch."""
        dev = self.coordinator.data.get(self.device_id, {})
        dps = dev.setdefault("dps_status", {})
        await self.coordinator.async_send_command(
            self.device_id,
            [{"code": self.dp_code, "value": True}],
        )
        dps[self.dp_code] = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off switch."""
        dev = self.coordinator.data.get(self.device_id, {})
        dps = dev.setdefault("dps_status", {})
        await self.coordinator.async_send_command(
            self.device_id,
            [{"code": self.dp_code, "value": False}],
        )
        dps[self.dp_code] = False
        self.async_write_ha_state()
