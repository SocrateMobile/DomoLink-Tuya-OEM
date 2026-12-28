"""DP Schema parser and validator based on official Tuya OEM product definitions."""
from __future__ import annotations

from dataclasses import dataclass, field
import base64
import json
import logging
from typing import Any, Literal

_LOGGER = logging.getLogger(__name__)

DPType = Literal["bool", "value", "enum", "string", "raw", "bitmap", "fault", "json"]


@dataclass
class DPSpec:
    """Specification of a single Tuya DataPoint from official product schema."""

    dp_id: str
    code: str
    name: str
    mode: str = "rw"  # "rw", "ro", "wr"
    dp_type: DPType = "string"
    min: float | None = None
    max: float | None = None
    step: float | None = None
    scale: int = 0
    unit: str | None = None
    range_options: list[str] = field(default_factory=list)
    raw_property: dict[str, Any] = field(default_factory=dict)

    @property
    def writable(self) -> bool:
        """Return True if DP can be controlled from Home Assistant."""
        return "w" in self.mode.lower()

    @property
    def readable(self) -> bool:
        """Return True if DP can be read from Home Assistant."""
        return "r" in self.mode.lower()

    def format_value(self, raw_val: Any) -> Any:
        """Format raw DP value applying scale factor if numeric."""
        if raw_val is None:
            return None
        if self.dp_type == "value" and isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
            scale = self.scale
            code_low = self.code.lower()
            if scale == 0:
                if any(k in code_low for k in ("temp_current", "va_temperature", "temp_set")) and abs(raw_val) > 65:
                    scale = 1
                elif any(k in code_low for k in ("humidity_value", "va_humidity")) and raw_val > 100:
                    scale = 1
            if scale > 0:
                scaled = raw_val / (10**scale)
                return round(scaled, scale)
            return raw_val
        return raw_val

    def coerce_to_raw(self, user_val: Any) -> Any:
        """Coerce user input to valid Tuya raw payload value according to schema constraints."""
        if self.dp_type == "bool":
            return bool(user_val)

        if self.dp_type == "value" and isinstance(user_val, (int, float)):
            # If user passed a scaled float, scale back to integer raw
            raw_val = user_val * (10**self.scale) if self.scale > 0 else user_val
            raw_val = float(raw_val)

            # Clamp between min and max
            if self.min is not None:
                raw_val = max(raw_val, float(self.min))
            if self.max is not None:
                raw_val = min(raw_val, float(self.max))

            # Step alignment if specified
            if self.step and self.step > 0:
                base = float(self.min or 0)
                steps = round((raw_val - base) / float(self.step))
                raw_val = base + steps * float(self.step)

            return int(round(raw_val))

        if self.dp_type == "enum":
            str_val = str(user_val)
            if self.range_options and str_val not in self.range_options:
                # Find closest case-insensitive match or keep original
                for opt in self.range_options:
                    if opt.lower() == str_val.lower():
                        return opt
            return str_val

        return user_val


_FRENCH_DP_LABELS: dict[str, str] = {
    "va_temperature": "Température",
    "temp_current": "Température",
    "temp_set": "Température cible",
    "va_humidity": "Humidité",
    "humidity_value": "Humidité",
    "battery_percentage": "Batterie",
    "battery_state": "État batterie",
    "battery": "Batterie",
    "switch": "Interrupteur",
    "switch_1": "Interrupteur",
    "switch_2": "Interrupteur 2",
    "switch_3": "Interrupteur 3",
    "switch_led": "Éclairage",
    "cur_power": "Puissance",
    "cur_voltage": "Tension",
    "cur_current": "Courant",
    "add_ele": "Consommation",
    "smoke_sensor_status": "Détection fumée",
    "smoke_sensor_state": "Détection fumée",
    "gas_sensor_status": "Détection gaz",
    "watersensor_state": "Fuite d'eau",
    "doorcontact_state": "Ouverture porte/fenêtre",
    "pir": "Détection mouvement",
    "pir_state": "Détection mouvement",
    "motion_switch": "Alerte mouvement",
    "basic_private": "Mode privé",
    "bright_value": "Luminosité",
    "bright_value_v2": "Luminosité",
    "temp_value": "Température couleur",
    "temp_value_v2": "Température couleur",
    "work_mode": "Mode",
    "child_lock": "Sécurité enfant",
    "countdown_1": "Minuteur",
    "relay_status": "État après coupure",
    "temp_unit_convert": "Unité température",
    "maxtemp_set": "Alerte temp. max",
    "mintemp_set": "Alerte temp. min",
    "maxhum_set": "Alerte hum. max",
    "minhum_set": "Alerte hum. min",
    "temp_alarm": "Alarme température",
    "hum_alarm": "Alarme humidité",
    # Covers / Blinds / Gates
    "control": "Commande volet",
    "mach_operate": "Commande volet",
    "percent_control": "Position cible",
    "percent_state": "Position actuelle",
    "position": "Position",
    "control_back_mode": "Sens moteur",
    # Climate / Heaters / TRV / AC
    "mode": "Mode",
    "eco": "Mode Éco",
    "frost": "Hors-gel",
    "window_check": "Détection fenêtre ouverte",
    "window_state": "Fenêtre ouverte",
    "valve_state": "État vanne",
    "heating_temp": "Température chauffage",
    "level": "Puissance chauffe",
    "timer_switch": "Programmation",
    "travel_switch": "Mode Vacances",
    "cur_mode": "Mode actuel",
    "travel_time": "Durée vacances",
    "week_data": "Planning hebdomadaire",
    "lock_switch": "Verrouillage enfant",
    # Fans / Air Purifiers / Dehumidifiers
    "fan_speed_enum": "Vitesse ventilateur",
    "fan_speed_percent": "Vitesse (%)",
    "speed": "Vitesse",
    "switch_horizontal": "Oscillation",
    "switch_vertical": "Oscillation verticale",
    "pm25": "Particules PM2.5",
    "air_quality": "Qualité d'air",
    "tvoc": "COV (TVOC)",
    "eco2": "CO₂",
    "filter_life": "Durée filtre",
    "filter_days": "Jours filtre",
    "dehumidify_set_value": "Humidité cible",
    "tank_full": "Réservoir plein",
    # Locks / Security
    "lock_motor_state": "État verrou",
    "unlock_ble": "Déverrouillage",
    "remote_no_dp_key": "Déverrouillage distant",
    "residual_electricity": "Batterie",
    "closed_opened": "État porte",
    # Pet / Litter / Feeders
    "manual_feed": "Distribution manuelle",
    "feed_report": "Dernière distribution",
    "clean": "Cycle nettoyage",
    "cleanup": "Cycle nettoyage",
    "cat_weight": "Poids chat",
    "excretion_times_day": "Passages / jour",
    "litter_level": "Niveau litière",
    # Energy phases
    "phase_a": "Phase A",
    "phase_b": "Phase B",
    "phase_c": "Phase C",
    "total_forward_energy": "Énergie totale",
    "power_factor": "Facteur de puissance",
    # Cameras (sp)
    "floodlight_switch": "Projecteur / Éclairage",
    "floodlight_lightness": "Luminosité projecteur",
    "decibel_switch": "Détection sonore",
    "decibel_sensitivity": "Sensibilité sonore",
    "record_switch": "Enregistrement SD",
    "record_mode": "Mode d'enregistrement",
    "siren_switch": "Sirène",
    "ipc_auto_siren": "Sirène automatique",
    "ipc_siren_duration": "Durée sirène",
    "ipc_siren_volume": "Volume sirène",
    "motion_area_switch": "Zone de détection",
    "humanoid_filter": "Filtre humain",
    "pir_switch": "Sensibilité PIR",
    "basic_indicator": "Voyant LED",
    "basic_flip": "Inversion image",
    "basic_osd": "Horodatage (OSD)",
    "basic_nightvision": "Vision nocturne",
    "nightvision_mode": "Vision nocturne",
    "basic_anti_flicker": "Anti-scintillement",
    "basic_device_volume": "Volume haut-parleur",
    "device_restart": "Redémarrer",
    "sd_storge": "Stockage SD",
    "sd_status": "État carte SD",
    "sd_format": "Formater carte SD",
    "sd_format_state": "Progression formatage SD",
    "wireless_electricity": "Batterie",
    "wireless_powermode": "Alimentation",
    "wireless_lowpower": "Seuil batterie faible",
    "wireless_awake": "Caméra éveillée",
    # Covers (clkg) & Security / Smoke
    "backlight_switch": "Rétroéclairage LED",
    "cur_calibration": "Calibration",
    "control_back": "Sens moteur",
    "quick_calibration_1": "Durée de course",
    "signal_quality": "Qualité signal",
    "smoke_sensor_state": "Détection fumée",
    # Plugs / Switches / Breakers (cz, pc, kg, dlq)
    "countdown": "Minuteur",
    "countdown_2": "Minuteur 2",
    "countdown_3": "Minuteur 3",
    "countdown_4": "Minuteur 4",
    "countdown_5": "Minuteur 5",
    "countdown_6": "Minuteur 6",
    "voltage_coe": "Coeff. tension (usine)",
    "electric_coe": "Coeff. courant (usine)",
    "power_coe": "Coeff. puissance (usine)",
    "electricity_coe": "Coeff. énergie (usine)",
    "test_bit": "Bit de test (usine)",
    "light_mode": "Mode voyant LED",
    "cycle_time": "Programmation cyclique",
    "random_time": "Mode aléatoire",
    "online_state": "État connexion",
}

# Tuya firmwares sometimes declare scale=1 on integer-only DPs (0..100 battery, 1..5 sd_status, 1..10 volume)
_INTEGER_NO_SCALE_CODES = {
    "wireless_electricity",
    "battery",
    "battery_percentage",
    "residual_electricity",
    "sd_status",
    "sd_format_state",
    "basic_device_volume",
}


def decode_tuya_phase_b64(raw_b64: str) -> dict[str, float] | None:
    """Decode Tuya Base64 8-byte energy phase payload into voltage (V), current (A), and power (W)."""
    if not raw_b64 or not isinstance(raw_b64, str):
        return None
    try:
        raw = base64.b64decode(raw_b64)
        if len(raw) < 8:
            return None
        voltage_v = round(((raw[0] << 8) | raw[1]) / 10.0, 1)
        current_a = round(((raw[2] << 16) | (raw[3] << 8) | raw[4]) / 1000.0, 3)
        power_w = round(float((raw[5] << 16) | (raw[6] << 8) | raw[7]), 1)
        return {"voltage_v": voltage_v, "current_a": current_a, "power_w": power_w}
    except Exception:
        return None


def _humanize_dp_name(code: str, raw_name: str | None) -> str:
    """Keep explicit Latin schema names; translate Chinese/CJK or raw code names to French."""
    code_low = code.lower().strip()
    raw_str = str(raw_name).strip() if raw_name is not None else ""
    has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in raw_str)

    if raw_str and not has_cjk and raw_str.lower() != code_low:
        return raw_str
    if code_low in _FRENCH_DP_LABELS:
        return _FRENCH_DP_LABELS[code_low]
    if has_cjk:
        if "温度" in raw_str:
            return "Température"
        if "湿度" in raw_str:
            return "Humidité"
        if "电池" in raw_str or "电量" in raw_str:
            return "Batterie"
        if "烟雾" in raw_str:
            return "Détection fumée"
        if "开关" in raw_str:
            return "Interrupteur"
        if "功率" in raw_str:
            return "Puissance"
        if "电压" in raw_str:
            return "Tension"
        if "电流" in raw_str:
            return "Courant"
    return code.replace("_", " ").capitalize()


def parse_dp_schema(schema_raw: Any, dp_names: dict[str, Any] | None = None) -> dict[str, DPSpec]:
    """Parse raw schema data returned by Tuya Mobile API into structured DPSpec dictionary."""
    specs: dict[str, DPSpec] = {}
    if not schema_raw:
        return specs

    dp_list: list[dict[str, Any]] = []

    # Handle stringified JSON or dict wrappers
    if isinstance(schema_raw, str):
        try:
            parsed = json.loads(schema_raw)
            if isinstance(parsed, list):
                dp_list = parsed
            elif isinstance(parsed, dict) and "schema" in parsed:
                return parse_dp_schema(parsed["schema"], dp_names)
        except Exception as e:
            _LOGGER.debug("Could not parse schema JSON string: %s", e)
            return specs
    elif isinstance(schema_raw, list):
        dp_list = schema_raw
    elif isinstance(schema_raw, dict):
        if "schema" in schema_raw:
            return parse_dp_schema(schema_raw["schema"], dp_names)
        elif "schemaInfo" in schema_raw:
            return parse_dp_schema(schema_raw["schemaInfo"], dp_names)
        else:
            # Maybe a dict of DP objects keyed by id
            dp_list = list(schema_raw.values())

    names_map = dp_names or {}

    for item in dp_list:
        if not isinstance(item, dict):
            continue

        dp_id = str(item.get("id") or item.get("dpId") or item.get("dp_id") or "")
        code = str(item.get("code") or dp_id)
        if not dp_id and not code:
            continue
        if not dp_id:
            dp_id = code

        # Human name: user dpName override -> clean French label -> schema name -> readable code
        name = names_map.get(dp_id) or _humanize_dp_name(code, item.get("name"))

        mode = str(item.get("mode") or "rw").lower()

        # Properties (min, max, step, scale, unit, range, and inner type when outer type == "obj")
        prop_data = item.get("property") or {}
        if isinstance(prop_data, str):
            try:
                prop_data = json.loads(prop_data)
            except Exception:
                prop_data = {}

        outer_type = str(item.get("type") or "").lower()
        inner_type = str(prop_data.get("type") or "").lower() if isinstance(prop_data, dict) else ""
        raw_type = inner_type if (outer_type in ("", "obj") and inner_type) else (outer_type or "string")
        if raw_type not in ("bool", "value", "enum", "string", "raw", "bitmap", "fault", "json"):
            raw_type = "string"

        min_val = prop_data.get("min")
        max_val = prop_data.get("max")
        step_val = prop_data.get("step")
        scale_val = int(prop_data.get("scale") or 0)
        unit_val = prop_data.get("unit") or None

        code_low = code.lower().strip()
        if code_low in _INTEGER_NO_SCALE_CODES and scale_val > 0:
            if code_low in ("sd_status", "sd_format_state") or (max_val is not None and float(max_val) <= 100):
                scale_val = 0
        if code_low in ("wireless_electricity", "battery", "battery_percentage", "residual_electricity") and not unit_val:
            unit_val = "%"

        range_opts: list[str] = []
        raw_range = prop_data.get("range")
        if isinstance(raw_range, list):
            range_opts = [str(x) for x in raw_range]
        elif isinstance(raw_range, str):
            try:
                range_opts = [str(x) for x in json.loads(raw_range)]
            except Exception:
                range_opts = [s.strip() for s in raw_range.split(",") if s.strip()]

        spec = DPSpec(
            dp_id=dp_id,
            code=code,
            name=name,
            mode=mode,
            dp_type=raw_type,  # type: ignore[arg-type]
            min=float(min_val) if min_val is not None else None,
            max=float(max_val) if max_val is not None else None,
            step=float(step_val) if step_val is not None else None,
            scale=scale_val,
            unit=unit_val,
            range_options=range_opts,
            raw_property=prop_data,
        )

        specs[dp_id] = spec
        if code and code != dp_id:
            specs[code] = spec

    return specs
