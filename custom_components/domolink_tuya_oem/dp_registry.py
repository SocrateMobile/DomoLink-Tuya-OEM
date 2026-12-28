"""DataPoint Registry and Device Classifier for DomoLink Tuya OEM."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

try:
    from .dp_schema import DPSpec, parse_dp_schema
except (ImportError, ValueError):
    from dp_schema import DPSpec, parse_dp_schema

_LOGGER = logging.getLogger(__name__)

# Tuya Cloud image CDN base
TUYA_IMAGE_CDN = "https://images.tuyaeu.com/"

# Categories mapping to major device types
LIGHT_CATEGORIES = {"dj", "dd", "dc", "xdd", "fwd", "jsq", "tgq", "tyndj", "fsd", "gyd", "mxd"}
SWITCH_CATEGORIES = {"kg", "cz", "pc", "tdq", "dlq", "zn", "zncz", "wkcz"}
CAMERA_CATEGORIES = {"sp", "znmj", "lyj", "mk", "sjsb", "camerad"}
CLIMATE_CATEGORIES = {"wk", "wkf", "qn", "kt", "rs", "ktkzq"}
COVER_CATEGORIES = {"cl", "clkg", "ckmkzq", "jdcljqr", "mc"}
SENSOR_CATEGORIES = {"wsdcg", "ldcg", "pm25", "co2bj", "hjjcy", "ywbj", "rqbj", "wg2", "szj", "zjq", "qxj", "ydcgq"}
SECURITY_CATEGORIES = {"pir", "mcs", "sj", "sos", "zd", "sg", "ms", "jtmspro", "videolock", "szms", "hps", "cobj", "mal"}
PET_CATEGORIES = {"msp", "cwwsq", "cwq", "cwysj", "mzj"}
IRRIGATION_CATEGORIES = {"sfkzq", "ggq", "fskg"}
APPLIANCE_CATEGORIES = {"yyj", "sd", "xyj", "xwj", "kfj", "bx", "dgnzk", "ds", "tv", "ykq", "fs", "cs", "kj"}
EV_CATEGORIES = {"cdz", "qcz", "xny", "ev", "obd"}

VALID_DEVICE_TYPES = (
    "light",
    "switch",
    "camera",
    "sensor",
    "security",
    "climate",
    "cover",
    "pet",
    "irrigation",
    "appliance",
    "ev",
)

# Keywords for semantic classification
LIGHT_KEYWORDS = ("ampoule", "bulb", "light", "lampe", "spot", "ruban", "strip", "e27", "gu10", "e14", "plafonnier", "luminaire", "led")
CAMERA_KEYWORDS = ("camera", "caméra", "cctv", "cam", "ipc", "webcam")
CLIMATE_KEYWORDS = ("thermostat", "radiateur", "heater", "climatiseur", "clim", "vanne", "trv", "chauffe-eau", "pac")
COVER_KEYWORDS = ("volet", "shutter", "blind", "curtain", "store", "garage", "portail", "gate")
SECURITY_KEYWORDS = (
    "mouvement", "motion", "pir", "radar", "mmwave", "detecteur", "détecteur",
    "porte", "door", "fenetre", "fenêtre", "contact", "fumee", "fumée", "smoke",
    "incendie", "fire", "monoxyde", "gaz", "gas", "fuite", "leak", "flood",
    "sirène", "sirene", "alarme", "alarm", "serrure", "lock", "empreinte",
    "fingerprint", "digicode", "verrou", "clavier", "keypad",
)
SENSOR_KEYWORDS = (
    "termo", "thermo", "hygro", "température", "temperature", "humidit",
    "bridge", "gateway", "passerelle", "piscine", "pool", "qualité eau",
    "qualite eau", "water quality", "ph", "orp", "chlore", "tds",
    "salinité", "salinite", "qualité air", "qualite air", "air quality",
    "co2", "pm25", "voc", "météo", "meteo", "pluie", "sol", "soil",
)
SWITCH_KEYWORDS = ("prise", "socket", "plug", "switch", "interrupteur", "multiprise", "relais", "relay")
PET_KEYWORDS = ("litiere", "litière", "litter", "amicura", "cura", "cat_litter", "catlitter", "cat", "chat", "pet", "croquette", "feeder", "tonepie", "petkit", "litterbox")
PET_DP_KEYS = (
    "cat_weight",
    "excretion_times_day",
    "excretion_time_day",
    "auto_clean",
    "manual_clean",
    "pour_sand",
    "smooth_sand",
    "delay_clean_time",
    "trash_status",
    "bin_full",
    "litter_full",
    "deodorization",
    "deodorize",
)
IRRIGATION_KEYWORDS = ("arrosage", "irrigation", "sprinkler", "goutte", "vanne eau", "water valve", "électrovanne", "electrovanne")
APPLIANCE_KEYWORDS = (
    "hotte", "hood", "aspirateur", "vacuum", "robot", "tv", "télé", "television",
    "telecommande", "télécommande", "lave-linge", "lave-vaisselle", "four", "oven",
    "frigo", "cafetiere", "cafetière", "purificateur", "purifier", "ventilateur", "deshumidificateur", "déshumidificateur",
)
EV_KEYWORDS = ("borne", "wallbox", "evse", "voiture", "vehicule", "véhicule", "obd", "chargeur ev")


def resolve_device_icon(icon_url: str | None, category: str = "") -> str:
    """Normalize and return a full URL for the product image."""
    if not icon_url:
        return ""
    icon_clean = icon_url.strip()
    if icon_clean.startswith("http://"):
        return "https://" + icon_clean[7:]
    if icon_clean.startswith("https://"):
        return icon_clean
    return f"{TUYA_IMAGE_CDN.rstrip('/')}/{icon_clean.lstrip('/')}"


def tuya_hsv_to_hs(hsv_hex: str) -> tuple[float, float]:
    """Convert Tuya hex string into Home Assistant (Hue 0..360, Saturation 0..100)."""
    if not hsv_hex or not isinstance(hsv_hex, str):
        return (0.0, 0.0)
    try:
        clean = hsv_hex.strip()
        # Format v2: 12 chars (HHHH SSSS VVVV) where H=0..360, S=0..1000, V=0..1000
        if len(clean) == 12:
            h = int(clean[0:4], 16)
            s = int(clean[4:8], 16) / 10.0
            return (float(max(0, min(360, h))), float(max(0.0, min(100.0, s))))
        # Format v1: 14 chars (RRGGBB HHHH SS VV) where H=0..360, S=0..255, V=0..255
        if len(clean) == 14:
            h = int(clean[6:10], 16)
            s = (int(clean[10:12], 16) / 255.0) * 100.0
            return (float(max(0, min(360, h))), float(max(0.0, min(100.0, s))))
        # Fallback 8 chars (HHHHSSVV)
        if len(clean) == 8:
            h = int(clean[0:4], 16)
            s = (int(clean[4:6], 16) / 255.0) * 100.0
            return (float(max(0, min(360, h))), float(max(0.0, min(100.0, s))))
    except Exception as err:
        _LOGGER.debug("Error decoding Tuya HSV string %s: %s", hsv_hex, err)
    return (0.0, 0.0)


def hs_to_tuya_hsv(hs_color: tuple[float, float], brightness: int = 255, version: int = 2) -> str:
    """Convert Home Assistant (Hue 0..360, Saturation 0..100) to Tuya hex HSV string."""
    h = max(0, min(360, int(hs_color[0])))
    s = max(0.0, min(100.0, hs_color[1]))
    v_norm = max(0.0, min(1.0, brightness / 255.0))

    if version == 2:
        # 12 chars: HHHH (0..360), SSSS (0..1000), VVVV (0..1000)
        s_val = int(s * 10)
        v_val = int(v_norm * 1000)
        return f"{h:04x}{s_val:04x}{v_val:04x}"
    else:
        # 14 chars format: 000000 + HHHH (0..360) + SS (0..255) + VV (0..255)
        s_val = int((s / 100.0) * 255)
        v_val = int(v_norm * 255)
        return f"000000{h:04x}{s_val:02x}{v_val:02x}"


@dataclass
class ParsedDP:
    """Detailed metadata for a parsed Tuya DataPoint."""
    dp_id: str
    code: str
    name: str
    dp_type: str
    value: Any
    raw_value: Any
    writable: bool = True
    unit: str | None = None
    min_val: float | None = None
    max_val: float | None = None
    scale: float = 1.0
    step: float | None = None
    options: list[str] | None = None


def classify_device(dev_data: dict[str, Any], user_override: str | None = None) -> str:
    """Classify device into one of the supported DomoLink Tuya device types."""
    if user_override and user_override in VALID_DEVICE_TYPES:
        return user_override

    cat = (dev_data.get("category") or "").lower()
    name = (dev_data.get("name") or "").lower()
    prod_name = (dev_data.get("product_name") or "").lower()
    dps = dev_data.get("dps_status") or dev_data.get("dps") or {}

    # 1. Category-based checks
    if cat in LIGHT_CATEGORIES:
        return "light"
    if cat in CAMERA_CATEGORIES:
        return "camera"
    # Tuya "msp" is shared by smart lock keypads/accessories AND some pet litter boxes:
    # security keywords (clavier, keypad, serrure, porte...) always win over pet.
    if cat == "msp" and (
        any(k in name for k in SECURITY_KEYWORDS)
        or any(k in prod_name for k in SECURITY_KEYWORDS)
    ):
        return "security"
    if cat in PET_CATEGORIES:
        return "pet"
    if cat in IRRIGATION_CATEGORIES:
        return "irrigation"
    if cat in EV_CATEGORIES:
        return "ev"
    if cat in APPLIANCE_CATEGORIES:
        return "appliance"
    if cat in CLIMATE_CATEGORIES:
        return "climate"
    if cat in COVER_CATEGORIES:
        return "cover"
    if cat in SECURITY_CATEGORIES:
        return "security"
    if cat in SENSOR_CATEGORIES:
        return "sensor"
    if cat in SWITCH_CATEGORIES:
        return "switch"

    # 2. Pet appliances (e.g. Amicura 65L smart litter boxes, feeders) must never be misclassified as cameras
    if any(k in name for k in PET_KEYWORDS) or any(k in prod_name for k in PET_KEYWORDS) or any(k in dps for k in PET_DP_KEYS):
        return "pet"

    # 2b. Irrigation, Lock, EV, Appliance Keywords & DPs
    if any(k in name for k in IRRIGATION_KEYWORDS) or any(k in prod_name for k in IRRIGATION_KEYWORDS) or any(k in dps for k in ("water_total", "flow_rate", "weather_delay", "irrigation_mode")):
        return "irrigation"

    if any(k in name for k in EV_KEYWORDS) or any(k in prod_name for k in EV_KEYWORDS) or any(k in dps for k in ("charge_cur_set", "energy_once", "charge_state", "work_state_ev")):
        return "ev"

    if any(k in name for k in APPLIANCE_KEYWORDS) or any(k in prod_name for k in APPLIANCE_KEYWORDS) or any(k in dps for k in ("hood_light", "suction", "clean_area", "clean_time")):
        return "appliance"

    # 3. Camera DPs & Keywords (semantic camera DPs only — never generic custom numeric DPs 101-255)
    if any(k in name for k in CAMERA_KEYWORDS) or any(k in prod_name for k in CAMERA_KEYWORDS):
        return "camera"
    if any(k in dps for k in ("basic_private", "motion_switch", "movement_detect_pic", "ptz_control", "record_switch", "sd_status", "wireless_awake")):
        return "camera"

    # 3. Explicit Switch / Socket / Plug / Strip Keywords
    if any(k in name for k in SWITCH_KEYWORDS) or any(k in prod_name for k in SWITCH_KEYWORDS):
        return "switch"

    # 4. Light DPs & Keywords (Careful: check type of DP 20!)
    if any(k in name for k in LIGHT_KEYWORDS) or any(k in prod_name for k in LIGHT_KEYWORDS):
        return "light"
    if any(k in dps for k in ("switch_led", "bright_value", "bright_value_v2", "temp_value", "colour_data", "colour_data_v2")):
        return "light"
    # Check numeric lighting DPs
    # Notice: In plugs, "20" is an int (voltage ~2300). In lights, "20" is a bool!
    dp20 = dps.get("20")
    if isinstance(dp20, bool) and any(k in dps for k in ("21", "22", "23", "24", "25")):
        return "light"
    if "1" in dps and isinstance(dps.get("1"), bool) and any(k in dps for k in ("2", "3", "4", "5")) and not any(k in dps for k in ("cur_power", "cur_voltage", "18", "19")):
        return "light"

    # 4. Climate DPs & Keywords
    if any(k in name for k in CLIMATE_KEYWORDS) or any(k in prod_name for k in CLIMATE_KEYWORDS):
        return "climate"
    if "temp_set" in dps or "target_temperature" in dps:
        return "climate"

    # 5. Cover DPs & Keywords
    if any(k in name for k in COVER_KEYWORDS) or any(k in prod_name for k in COVER_KEYWORDS):
        return "cover"
    if "percent_control" in dps or ("control" in dps and str(dps.get("control")).lower() in ("open", "close", "stop")):
        return "cover"

    # 6. Security (motion / radar / door / smoke / fire / co / gas / leak)
    if any(k in name for k in SECURITY_KEYWORDS) or any(k in prod_name for k in SECURITY_KEYWORDS):
        return "security"
    if any(k in dps for k in ("pir", "doorcontact_state", "presence_state", "human_motion_state", "watersensor_state", "smoke_sensor_state", "smoke_sensor_status", "gas_sensor_state", "co_state", "target_dis_closest", "unlock_fingerprint", "unlock_password", "unlock_card", "unlock_app", "lock_motor_state", "door_opened")):
        return "security"

    # 7. Environment / Pool Water Quality / Air Quality Sensors & Bridges
    if any(k in name for k in SENSOR_KEYWORDS) or any(k in prod_name for k in SENSOR_KEYWORDS):
        return "sensor"
    if any(k in dps for k in ("va_temperature", "va_humidity", "humidity_value", "ph", "orp", "tds", "ec", "salinity", "cl", "co2_value", "pm25_value", "voc_value", "ch2o_value", "soil_moisture")):
        return "sensor"

    # 8. Default fallback: switch
    return "switch"


def parse_device_capabilities(dev_data: dict[str, Any], user_overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Extract full capabilities, DPs and metadata of a Tuya device."""
    dev_id = dev_data.get("id") or dev_data.get("devId") or dev_data.get("device_id") or ""
    dps = dev_data.get("dps_status") or dev_data.get("dps") or {}
    overrides = (user_overrides or {}).get(dev_id, {})
    forced_type = overrides.get("forced_type")

    dev_type = classify_device(dev_data, user_override=forced_type)
    icon_raw = dev_data.get("icon_url") or dev_data.get("icon") or dev_data.get("iconUrl")
    icon_url = resolve_device_icon(icon_raw, dev_data.get("category", ""))

    # Online status resolution: local active or cloud online
    is_online = dev_data.get("online")
    if is_online is None:
        is_online = dev_data.get("isOnline")
    if is_online is None:
        is_online = dev_data.get("cloudOnline", True)
    is_online = bool(is_online)

    schema_specs = parse_dp_schema(
        dev_data.get("schema_info") or dev_data.get("schema"),
        dp_names=dev_data.get("dp_names"),
    )

    parsed_dps: dict[str, ParsedDP] = {}
    for code, val in dps.items():
        code_str = str(code)
        spec = schema_specs.get(code_str)
        if spec:
            scaled_val = spec.format_value(val)
            dp_label = spec.name
            if dp_label == "Commande volet" and dev_type != "cover":
                dp_label = "État / Contrôle"
            parsed_dps[code_str] = ParsedDP(
                dp_id=code_str,
                code=spec.code,
                name=dp_label,
                dp_type=spec.dp_type,
                value=scaled_val,
                raw_value=val,
                writable=spec.writable,
                unit=spec.unit,
                min_val=spec.min,
                max_val=spec.max,
                step=spec.step,
                scale=10**spec.scale if spec.scale > 0 else 1.0,
                options=spec.range_options if spec.range_options else None,
            )
        else:
            parsed_dps[code_str] = _parse_single_dp(code_str, val, dev_type)

    # Lighting capabilities
    light_caps: dict[str, Any] = {}
    if dev_type == "light":
        light_caps = _detect_light_caps(dps)

    # Camera capabilities
    camera_caps: dict[str, Any] = {}
    if dev_type == "camera":
        camera_caps = _detect_camera_caps(dps)

    # Pet / Litter Box capabilities
    pet_caps: dict[str, Any] = {}
    if dev_type == "pet":
        pet_caps = _detect_pet_caps(dps, parsed_dps)

    # Climate / Thermostat / Fil-pilote capabilities
    climate_caps: dict[str, Any] = {}
    if dev_type == "climate":
        climate_caps = _detect_climate_caps(dps, parsed_dps)

    return {
        "device_id": dev_id,
        "name": overrides.get("custom_name") or dev_data.get("name") or dev_data.get("custom_name") or f"Appareil {dev_id[:6]}",
        "product_name": dev_data.get("product_name") or dev_data.get("model") or "Tuya OEM",
        "category": dev_data.get("category", ""),
        "device_type": dev_type,
        "icon_url": icon_url,
        "online": is_online,
        "ip": overrides.get("ip") or dev_data.get("ip") or "",
        "local_key": dev_data.get("local_key") or "",
        "parsed_dps": parsed_dps,
        "raw_dps": dps,
        "schema_specs": schema_specs,
        "light_caps": light_caps,
        "camera_caps": camera_caps,
        "pet_caps": pet_caps,
        "climate_caps": climate_caps,
    }


def _parse_single_dp(code: str, val: Any, dev_type: str) -> ParsedDP:
    """Map a single DP into human-readable metadata."""
    # Common codes
    dp_type = "string"
    unit = None
    scale = 1.0
    name = f"DP {code}"
    writable = True
    options = None

    if isinstance(val, bool):
        dp_type = "bool"
    elif isinstance(val, (int, float)):
        dp_type = "int" if isinstance(val, int) else "float"

    # Pet / Cat Litter Box DPs (Amicura 65L / Cura / Tuya msp)
    if (dev_type == "pet" and code == "4") or code == "auto_clean":
        name = "Nettoyage automatique"
        dp_type = "bool"
    elif code in ("manual_clean", "clean") or (dev_type == "pet" and code == "9"):
        name = "Nettoyage manuel"
        dp_type = "bool"
    elif code in ("pour_sand", "empty", "empty_cat_litter") or (dev_type == "pet" and code == "101" and isinstance(val, bool)):
        name = "Vidange complète"
        dp_type = "bool"
    elif code in ("smooth_sand", "level") or (dev_type == "pet" and code == "102" and isinstance(val, bool)):
        name = "Lissage de la litière"
        dp_type = "bool"
    elif code in ("deodorization", "deodorize", "uv") or (dev_type == "pet" and code == "17" and isinstance(val, bool)):
        name = "Désodorisation / UV"
        dp_type = "bool"
    elif code == "child_lock":
        name = "Verrouillage enfant"
        dp_type = "bool"
    elif code in ("sleep", "quiet_mode", "do_not_disturb"):
        name = "Mode nuit"
        dp_type = "bool"
    elif code == "kitten_mode":
        name = "Mode chaton"
        dp_type = "bool"
    elif code == "light" or (dev_type == "pet" and code == "16"):
        name = "Éclairage / Veilleuse"
        dp_type = "bool"
    elif code == "delay_clean_time" or (dev_type == "pet" and code == "5"):
        name = "Délai avant nettoyage"
        dp_type = "int"
        unit = "min"
    elif code == "cat_weight" or (dev_type == "pet" and code == "6"):
        name = "Poids du chat"
        dp_type = "float"
        unit = "kg"
        scale = 0.001 if isinstance(val, (int, float)) and val > 100 else 1.0
        writable = False
    elif code == "excretion_times_day" or (dev_type == "pet" and code == "7"):
        name = "Passages du jour"
        dp_type = "int"
        writable = False
    elif code == "excretion_time_day" or (dev_type == "pet" and code == "8"):
        name = "Durée dernier passage"
        dp_type = "int"
        unit = "s"
        writable = False
    elif code in ("trash_status", "bin_full", "litter_full"):
        name = "Bac à déchets plein"
        dp_type = "bool"
        writable = False
    elif code in ("cat_in", "cat_near"):
        name = "Présence chat"
        dp_type = "bool"
        writable = False
    elif dev_type == "pet" and code in ("status", "24"):
        name = "Statut"
        dp_type = "enum"
        writable = False
        options = ["standby", "clean", "cat_in", "cat_near", "clear_sand", "deodorization", "level", "pause"]
    elif dev_type == "pet" and code in ("fault", "22"):
        name = "Alerte / Défaut"
        dp_type = "string"
        writable = False
    # Pool / Water quality DPs
    elif code == "ph":
        name = "pH Eau"
        dp_type = "float"
        unit = "pH"
        scale = 0.01 if isinstance(val, (int, float)) and val > 20 else 1.0
        writable = False
    elif code == "orp":
        name = "ORP (Redox)"
        dp_type = "int"
        unit = "mV"
        writable = False
    elif code == "tds":
        name = "TDS"
        dp_type = "int"
        unit = "ppm"
        writable = False
    elif code == "ec":
        name = "Conductivité (EC)"
        dp_type = "int"
        unit = "µS/cm"
        writable = False
    elif code == "salinity":
        name = "Salinité"
        dp_type = "int"
        unit = "ppm"
        writable = False
    elif code in ("cl", "chlorine", "free_chlorine"):
        name = "Chlore"
        dp_type = "float"
        unit = "mg/L"
        scale = 0.1 if isinstance(val, (int, float)) and val > 20 else 1.0
        writable = False
    elif code == "water_temp":
        name = "Température eau"
        dp_type = "float"
        unit = "°C"
        scale = 0.1 if isinstance(val, (int, float)) and val > 100 else 1.0
        writable = False
    # Air quality & Weather DPs
    elif code in ("co2_value", "co2"):
        name = "CO2"
        dp_type = "int"
        unit = "ppm"
        writable = False
    elif code in ("pm25_value", "pm25"):
        name = "Particules PM2.5"
        dp_type = "int"
        unit = "µg/m³"
        writable = False
    elif code in ("pm10_value", "pm10"):
        name = "Particules PM10"
        dp_type = "int"
        unit = "µg/m³"
        writable = False
    elif code in ("voc_value", "tvoc"):
        name = "COV (TVOC)"
        dp_type = "float"
        unit = "ppm"
        writable = False
    elif code in ("ch2o_value", "hcho"):
        name = "Formaldéhyde (HCHO)"
        dp_type = "float"
        unit = "mg/m³"
        writable = False
    elif code == "soil_moisture":
        name = "Humidité du sol"
        dp_type = "int"
        unit = "%"
        writable = False
    # Radar mmWave / Security / Fire / Gas / CO
    elif code == "target_dis_closest":
        name = "Distance cible"
        dp_type = "float"
        unit = "m"
        scale = 0.01 if isinstance(val, (int, float)) and val > 20 else 1.0
        writable = False
    elif code == "radar_sensitivity":
        name = "Sensibilité radar"
        dp_type = "int"
    elif code == "presence_state":
        name = "Présence"
        dp_type = "string"
        writable = False
    elif code == "human_motion_state":
        name = "Mouvement humain"
        dp_type = "string"
        writable = False
    elif code in ("gas_sensor_state", "co_state", "smoke_sensor_status"):
        name = "Alerte Gaz / Fumée / CO"
        dp_type = "string"
        writable = False
    # Irrigation
    elif code in ("water_total", "total_water"):
        name = "Volume d'eau total"
        dp_type = "float"
        unit = "L"
        writable = False
    elif code == "flow_rate":
        name = "Débit d'eau"
        dp_type = "float"
        unit = "L/min"
        writable = False
    elif code in ("countdown_1", "countdown"):
        name = "Minuteur"
        dp_type = "int"
        unit = "s"
    # Smart Locks
    elif code == "residual_electricity":
        name = "Batterie serrure"
        dp_type = "int"
        unit = "%"
        writable = False
    elif code in ("door_opened", "lock_motor_state"):
        name = "État serrure / porte"
        dp_type = "bool"
        writable = False
    # EV Chargers & Vehicles
    elif code == "charge_cur_set":
        name = "Courant de charge"
        dp_type = "int"
        unit = "A"
    elif code == "energy_once":
        name = "Énergie session"
        dp_type = "float"
        unit = "kWh"
        scale = 0.01
        writable = False
    elif code in ("charge_state", "work_state_ev"):
        name = "Statut charge EV"
        dp_type = "string"
        writable = False
    # Mapping by known code/id
    elif code in ("20", "switch_led", "1", "switch", "switch_1"):
        if dev_type == "light" or isinstance(val, bool):
            name = "Interrupteur"
            dp_type = "bool"
        elif code == "20" and isinstance(val, (int, float)):
            name = "Tension"
            dp_type = "float"
            unit = "V"
            scale = 0.1
    elif code in ("22", "bright_value", "bright_value_v2", "3"):
        name = "Luminosité"
        dp_type = "int"
        unit = "%"
    elif code in ("23", "temp_value", "temp_value_v2", "4"):
        name = "Température de blanc"
        dp_type = "int"
        unit = "K"
    elif code in ("24", "colour_data", "colour_data_v2", "5"):
        name = "Couleur RVB/HSV"
        dp_type = "hsv"
    elif code in ("21", "work_mode", "2"):
        name = "Mode d'éclairage"
        dp_type = "enum"
        options = ["white", "colour", "scene", "music"]
    elif code in ("cur_power", "18"):
        name = "Puissance"
        dp_type = "float"
        unit = "W"
        scale = 0.1
    elif code in ("cur_current", "19"):
        name = "Courant"
        dp_type = "float"
        unit = "mA"
    elif code in ("cur_voltage", "20") and dev_type == "switch":
        name = "Tension"
        dp_type = "float"
        unit = "V"
        scale = 0.1
    elif code in ("add_ele", "17"):
        name = "Énergie consommée"
        dp_type = "float"
        unit = "kWh"
        scale = 0.01
    elif code in ("va_temperature", "temp_current"):
        name = "Température"
        dp_type = "float"
        unit = "°C"
        scale = 0.1 if isinstance(val, (int, float)) and val > 100 else 1.0
    elif code in ("va_humidity", "humidity_value"):
        name = "Humidité"
        dp_type = "int"
        unit = "%"
    elif code in ("battery_percentage", "battery"):
        name = "Batterie"
        dp_type = "int"
        unit = "%"
    elif code in ("basic_private", "105"):
        name = "Mode privé (veille)"
        dp_type = "bool"
    elif code in ("motion_switch", "134"):
        name = "Détection de mouvement"
        dp_type = "bool"
    elif code in ("siren_switch", "159"):
        name = "Sirène alarme"
        dp_type = "bool"
    elif code in ("nightvision_mode", "108"):
        name = "Vision nocturne"
        dp_type = "enum"

    return ParsedDP(
        dp_id=code,
        code=code,
        name=name,
        dp_type=dp_type,
        value=val,
        raw_value=val,
        writable=writable,
        unit=unit,
        scale=scale,
        options=options,
    )


def _detect_light_caps(dps: dict[str, Any]) -> dict[str, Any]:
    """Detect specific DPs used by a lighting device."""
    switch_dp = "20" if "20" in dps and isinstance(dps["20"], bool) else ("switch_led" if "switch_led" in dps else "1")
    bright_dp = None
    for b in ("22", "bright_value_v2", "bright_value", "3"):
        if b in dps:
            bright_dp = b
            break

    temp_dp = None
    for t in ("23", "temp_value_v2", "temp_value", "4"):
        if t in dps:
            temp_dp = t
            break

    color_dp = None
    for c in ("24", "colour_data_v2", "colour_data", "5"):
        if c in dps:
            color_dp = c
            break

    mode_dp = None
    for m in ("21", "work_mode", "2"):
        if m in dps:
            mode_dp = m
            break

    return {
        "switch_dp": switch_dp,
        "bright_dp": bright_dp,
        "temp_dp": temp_dp,
        "color_dp": color_dp,
        "mode_dp": mode_dp,
        "supports_brightness": bright_dp is not None,
        "supports_color_temp": temp_dp is not None,
        "supports_color": color_dp is not None,
    }


def _detect_camera_caps(dps: dict[str, Any]) -> dict[str, Any]:
    """Detect specific DPs used by a camera device."""
    private_dp = "105" if "105" in dps else ("basic_private" if "basic_private" in dps else None)
    motion_dp = "134" if "134" in dps else ("motion_switch" if "motion_switch" in dps else None)
    siren_dp = "159" if "159" in dps else ("siren_switch" if "siren_switch" in dps else None)
    nightvision_dp = (
        "124" if "124" in dps
        else ("108" if "108" in dps else ("nightvision_mode" if "nightvision_mode" in dps else None))
    )
    motion_pic_dp = "115" if "115" in dps else ("movement_detect_pic" if "movement_detect_pic" in dps else None)
    floodlight_dp = "138" if "138" in dps else ("floodlight_switch" if "floodlight_switch" in dps else None)
    floodlight_bright_dp = "158" if "158" in dps else ("floodlight_lightness" if "floodlight_lightness" in dps else None)
    record_dp = "150" if "150" in dps else ("record_switch" if "record_switch" in dps else None)
    decibel_dp = "139" if "139" in dps else ("decibel_switch" if "decibel_switch" in dps else None)
    humanoid_dp = "170" if "170" in dps else ("humanoid_filter" if "humanoid_filter" in dps else None)
    battery_dp = "145" if "145" in dps else ("wireless_electricity" if "wireless_electricity" in dps else None)
    sd_storage_dp = "109" if "109" in dps else ("sd_storge" if "sd_storge" in dps else None)
    sd_status_dp = "110" if "110" in dps else ("sd_status" if "sd_status" in dps else None)

    return {
        "private_dp": private_dp,
        "motion_dp": motion_dp,
        "siren_dp": siren_dp,
        "nightvision_dp": nightvision_dp,
        "motion_pic_dp": motion_pic_dp,
        "floodlight_dp": floodlight_dp,
        "floodlight_bright_dp": floodlight_bright_dp,
        "record_dp": record_dp,
        "decibel_dp": decibel_dp,
        "humanoid_dp": humanoid_dp,
        "battery_dp": battery_dp,
        "sd_storage_dp": sd_storage_dp,
        "sd_status_dp": sd_status_dp,
    }


def _detect_pet_caps(dps: dict[str, Any], parsed_dps: dict[str, ParsedDP] | None = None) -> dict[str, Any]:
    """Detect specific DPs used by a pet / self-cleaning cat litter box device."""
    def _pick(*candidates: str) -> str | None:
        for c in candidates:
            if c in dps:
                return c
        return None

    def _pick_by_code(*codes: str, writable_only: bool = False) -> str | None:
        if not parsed_dps:
            return None
        code_set = {c.lower() for c in codes}
        for dp_id, pd in parsed_dps.items():
            if pd.code.lower() in code_set and (not writable_only or pd.writable):
                return dp_id
        return None

    def _pick_by_name(*keywords: str, writable_only: bool = True) -> str | None:
        if not parsed_dps:
            return None
        for dp_id, pd in parsed_dps.items():
            label = f"{pd.code} {pd.name}".lower()
            if any(k in label for k in keywords) and (not writable_only or pd.writable):
                return dp_id
        return None

    clean_dp = (
        _pick("manual_clean", "clean", "clean_switch")
        or _pick_by_code("manual_clean", "clean", "clean_switch", writable_only=True)
        or _pick_by_name("nettoyage manuel", "cycle nettoyage", "manual_clean")
        or ("9" if "9" in dps else None)
    )
    auto_clean_dp = (
        _pick("auto_clean")
        or _pick_by_code("auto_clean", writable_only=True)
        or _pick_by_name("nettoyage auto", "auto_clean")
        or ("4" if "4" in dps else None)
    )
    empty_dp = (
        _pick("pour_sand", "empty", "empty_cat_litter")
        or _pick_by_code("pour_sand", "empty", "empty_cat_litter", writable_only=True)
        or _pick_by_name("vidange", "pour_sand", "empty_cat_litter")
    )
    level_dp = (
        _pick("smooth_sand", "level")
        or _pick_by_code("smooth_sand", "level", writable_only=True)
        or _pick_by_name("lissage", "smooth_sand")
    )
    deodorize_dp = (
        _pick("deodorization", "deodorize", "deodorizer_box", "uv")
        or _pick_by_code("deodorization", "deodorize", "deodorizer_box", "uv", writable_only=True)
        or _pick_by_name("désodoris", "deodoriz")
        or ("17" if "17" in dps and isinstance(dps.get("17"), bool) else None)
    )
    child_lock_dp = (
        _pick("child_lock")
        or _pick_by_code("child_lock", writable_only=True)
        or _pick_by_name("enfant", "child_lock")
    )
    light_dp = _pick("light", "16") or _pick_by_code("light", writable_only=True)
    sleep_dp = _pick("sleep", "quiet_mode", "do_not_disturb") or _pick_by_code("sleep", "quiet_mode", "do_not_disturb", writable_only=True)
    history_dp = _pick("history_record") or _pick_by_code("history_record")

    # Detect enum-based clean cycle (e.g. PetSafe SmartSpin DP 106: ["standby", "cleaning", "pause"])
    clean_type = "bool"
    clean_options: list[str] = []
    clean_start_val: Any = True
    clean_pause_val: Any = None
    clean_stop_val: Any = False
    if clean_dp and parsed_dps and clean_dp in parsed_dps:
        cpd = parsed_dps[clean_dp]
        if cpd.dp_type == "enum" or (cpd.options and isinstance(cpd.options, list)):
            clean_type = "enum"
            clean_options = [str(o) for o in (cpd.options or [])]
            low_map = [(o, o.lower()) for o in clean_options]
            clean_start_val = next(
                (o for o, lo in low_map if any(k in lo for k in ("clean", "start", "run", "scoop", "spin"))),
                clean_options[1] if len(clean_options) > 1 else "cleaning",
            )
            clean_pause_val = next((o for o, lo in low_map if "pause" in lo), None)
            clean_stop_val = next(
                (o for o, lo in low_map if any(k in lo for k in ("standby", "stop", "idle", "cancel", "off"))),
                clean_options[0] if clean_options else "standby",
            )

    return {
        "clean_dp": clean_dp,
        "clean_type": clean_type,
        "clean_options": clean_options,
        "clean_start_val": clean_start_val,
        "clean_pause_val": clean_pause_val,
        "clean_stop_val": clean_stop_val,
        "auto_clean_dp": auto_clean_dp,
        "empty_dp": empty_dp,
        "level_dp": level_dp,
        "deodorize_dp": deodorize_dp,
        "child_lock_dp": child_lock_dp,
        "light_dp": light_dp,
        "sleep_dp": sleep_dp,
        "kitten_dp": _pick("kitten_mode") or _pick_by_code("kitten_mode", writable_only=True),
        "delay_dp": _pick("delay_clean_time", "5") or _pick_by_code("delay_clean_time", writable_only=True),
        "weight_dp": _pick("cat_weight", "6") or _pick_by_code("cat_weight"),
        "visits_dp": _pick("excretion_times_day", "7") or _pick_by_code("excretion_times_day"),
        "duration_dp": _pick("excretion_time_day", "8") or _pick_by_code("excretion_time_day"),
        "bin_full_dp": _pick("trash_status", "bin_full", "litter_full") or _pick_by_code("trash_status", "bin_full", "litter_full"),
        "presence_dp": _pick("cat_in", "cat_near") or _pick_by_code("cat_in", "cat_near"),
        "status_dp": _pick("status", "24") or _pick_by_code("status"),
        "fault_dp": _pick("fault", "22") or _pick_by_code("fault"),
        "history_dp": history_dp,
    }


def _detect_climate_caps(
    dps: dict[str, Any], parsed_dps: dict[str, ParsedDP] | None = None
) -> dict[str, Any]:
    """Detect thermostat / fil-pilote heater DPs across string and numeric DP schemas (e.g. eCosy wk)."""
    def _pick(*keys: str) -> str | None:
        for k in keys:
            if k in dps:
                return k
        return None

    def _pick_by_code(*codes: str, writable_only: bool = False) -> str | None:
        if not parsed_dps:
            return None
        targets = {c.lower() for c in codes}
        for dp_id, pdp in parsed_dps.items():
            if writable_only and not pdp.writable:
                continue
            if (pdp.code or "").lower() in targets:
                return dp_id
        return None

    power_dp = _pick_by_code("switch", "power", writable_only=True) or _pick("switch", "1")
    temp_set_dp = _pick_by_code("temp_set", "target_temperature", "heating_temp", writable_only=True) or _pick("temp_set", "16")
    temp_cur_dp = _pick_by_code("temp_current", "va_temperature", "current_temperature") or _pick("temp_current", "24")
    mode_dp = _pick_by_code("mode", "work_mode", writable_only=True) or _pick("mode", "2")
    cur_mode_dp = _pick_by_code("cur_mode") or _pick("cur_mode", "104")
    program_dp = _pick_by_code("timer_switch", "program", writable_only=True) or _pick("timer_switch")
    holiday_dp = _pick_by_code("travel_switch", "holiday_mode", writable_only=True) or _pick("travel_switch")
    child_lock_dp = _pick_by_code("lock_switch", "child_lock", "lock", writable_only=True) or _pick("child_lock", "lock_switch")

    mode_options: list[str] = []
    if mode_dp and parsed_dps and mode_dp in parsed_dps and parsed_dps[mode_dp].options:
        mode_options = [str(o) for o in parsed_dps[mode_dp].options]

    min_temp: float | None = None
    max_temp: float | None = None
    temp_step: float | None = None
    temp_set_scale = 1.0
    if temp_set_dp and parsed_dps and temp_set_dp in parsed_dps:
        ts = parsed_dps[temp_set_dp]
        temp_set_scale = float(ts.scale or 1.0)
        if ts.min_val is not None:
            min_temp = round(float(ts.min_val) / temp_set_scale, 1) if temp_set_scale > 1 else float(ts.min_val)
        if ts.max_val is not None:
            max_temp = round(float(ts.max_val) / temp_set_scale, 1) if temp_set_scale > 1 else float(ts.max_val)
        if ts.step is not None:
            temp_step = round(float(ts.step) / temp_set_scale, 1) if temp_set_scale > 1 else float(ts.step)

    temp_cur_scale = 1.0
    if temp_cur_dp and parsed_dps and temp_cur_dp in parsed_dps:
        temp_cur_scale = float(parsed_dps[temp_cur_dp].scale or 1.0)

    return {
        "power_dp": power_dp,
        "temp_set_dp": temp_set_dp,
        "temp_set_scale": temp_set_scale,
        "temp_current_dp": temp_cur_dp,
        "temp_current_scale": temp_cur_scale,
        "min_temp": min_temp,
        "max_temp": max_temp,
        "temp_step": temp_step,
        "mode_dp": mode_dp,
        "mode_options": mode_options,
        "cur_mode_dp": cur_mode_dp,
        "program_dp": program_dp,
        "holiday_dp": holiday_dp,
        "child_lock_dp": child_lock_dp,
    }
