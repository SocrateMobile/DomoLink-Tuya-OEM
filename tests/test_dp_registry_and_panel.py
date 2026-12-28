"""Unit tests for DomoLink Tuya OEM DP Registry, Manifest and Capabilities."""
import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPONENT_DIR = os.path.join(REPO_ROOT, "custom_components", "domolink_tuya_oem")
if COMPONENT_DIR not in sys.path:
    sys.path.insert(0, COMPONENT_DIR)

# Load dp_schema first
schema_spec = importlib.util.spec_from_file_location(
    "dp_schema",
    os.path.join(COMPONENT_DIR, "dp_schema.py"),
)
dp_schema = importlib.util.module_from_spec(schema_spec)
sys.modules["dp_schema"] = dp_schema
schema_spec.loader.exec_module(dp_schema)

# Load dp_registry directly without executing __init__.py
spec = importlib.util.spec_from_file_location(
    "dp_registry",
    os.path.join(COMPONENT_DIR, "dp_registry.py"),
)
dp_registry = importlib.util.module_from_spec(spec)
sys.modules["dp_registry"] = dp_registry
spec.loader.exec_module(dp_registry)

# Load tuya_api for is_private_lan_ip
api_spec = importlib.util.spec_from_file_location(
    "tuya_api",
    os.path.join(COMPONENT_DIR, "tuya_api.py"),
)
tuya_api = importlib.util.module_from_spec(api_spec)
sys.modules["tuya_api"] = tuya_api
api_spec.loader.exec_module(tuya_api)

# Load tuya_local
local_spec = importlib.util.spec_from_file_location(
    "tuya_local",
    os.path.join(COMPONENT_DIR, "tuya_local.py"),
)
tuya_local = importlib.util.module_from_spec(local_spec)
sys.modules["tuya_local"] = tuya_local
local_spec.loader.exec_module(tuya_local)

# Load dp_schema
schema_spec = importlib.util.spec_from_file_location(
    "dp_schema",
    os.path.join(COMPONENT_DIR, "dp_schema.py"),
)
dp_schema = importlib.util.module_from_spec(schema_spec)
sys.modules["dp_schema"] = dp_schema
schema_spec.loader.exec_module(dp_schema)

# Load lan_resolver
lan_spec = importlib.util.spec_from_file_location(
    "lan_resolver",
    os.path.join(COMPONENT_DIR, "lan_resolver.py"),
)
lan_resolver = importlib.util.module_from_spec(lan_spec)
sys.modules["lan_resolver"] = lan_resolver
lan_spec.loader.exec_module(lan_resolver)

classify_device = dp_registry.classify_device
resolve_device_icon = dp_registry.resolve_device_icon
tuya_hsv_to_hs = dp_registry.tuya_hsv_to_hs
hs_to_tuya_hsv = dp_registry.hs_to_tuya_hsv
parse_device_capabilities = dp_registry.parse_device_capabilities
is_private_lan_ip = tuya_api.is_private_lan_ip


def test_manifest_structure_and_version():
    """Verify manifest.json has valid domain, codeowners, and version 2.3.0."""
    manifest_path = os.path.join(COMPONENT_DIR, "manifest.json")
    assert os.path.isfile(manifest_path)
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    assert manifest["domain"] == "domolink_tuya_oem"
    assert manifest["name"] == "DomoLink Tuya OEM Multi-Brand"
    assert manifest["version"].startswith("3.2.")
    assert "@SocrateMobile" in manifest["codeowners"]
    assert "tuya-mobile>=1.2.0" in manifest["requirements"]
    assert any("tinytuya" in req for req in manifest["requirements"])
    assert "dhcp" in manifest and len(manifest["dhcp"]) > 0


def test_translations_parity():
    """Verify fr.json and en.json exist and match keys."""
    fr_path = os.path.join(COMPONENT_DIR, "translations", "fr.json")
    en_path = os.path.join(COMPONENT_DIR, "translations", "en.json")
    assert os.path.isfile(fr_path)
    assert os.path.isfile(en_path)
    with open(fr_path, "r", encoding="utf-8") as f:
        fr = json.load(f)
    with open(en_path, "r", encoding="utf-8") as f:
        en = json.load(f)
    assert "config" in fr and "config" in en
    assert "brand_restricted" in fr["config"]["error"]
    assert "brand_restricted" in en["config"]["error"]


def test_resolve_device_icon():
    """Test icon url normalization with CDN and protocols."""
    assert resolve_device_icon(None) == ""
    assert resolve_device_icon("") == ""
    assert resolve_device_icon("http://example.com/pic.png") == "https://example.com/pic.png"
    assert resolve_device_icon("https://cdn.tuya.com/pic.png") == "https://cdn.tuya.com/pic.png"
    assert resolve_device_icon("smart/icon/ay15.png") == "https://images.tuyaeu.com/smart/icon/ay15.png"


def test_classify_device():
    """Test device classification for all types."""
    # 1. Bulb by category
    assert classify_device({"category": "dj", "name": "Device 1"}) == "light"
    # 2. Bulb by DPs (numeric)
    assert classify_device({"name": "Ampoule Salon", "dps_status": {"20": True, "22": 500, "23": 400}}) == "light"
    # 3. Plug with DP 20 as voltage (not light!)
    plug_dev = {
        "name": "Prise Cuisine",
        "category": "cz",
        "dps_status": {"1": True, "18": 1500, "19": 6500, "20": 2305},
    }
    assert classify_device(plug_dev) == "switch"
    # Power Strip with multi-switch DPs (21, 22, 23, 24) must be switch, not light
    power_strip = {
        "name": "LSC Prise Multiple",
        "product_name": "Power Strip",
        "dps_status": {"1": True, "20": 2300, "21": True, "22": False, "23": True, "24": False},
    }
    assert classify_device(power_strip) == "switch"
    # 4. Camera by category and DPs
    cam_dev = {
        "name": "Camera Entree",
        "category": "sp",
        "dps_status": {"105": False, "134": True},
    }
    assert classify_device(cam_dev) == "camera"
    # 5. Security PIR detector
    pir_dev = {
        "name": "Detecteur Couloir",
        "category": "pir",
        "dps_status": {"pir": "pir"},
    }
    assert classify_device(pir_dev) == "security"
    # 6. Climate thermostat
    wk_dev = {
        "name": "Thermostat Salon",
        "category": "wk",
        "dps_status": {"temp_set": 200, "temp_current": 195},
    }
    assert classify_device(wk_dev) == "climate"
    # 7. Shutter / Cover
    cl_dev = {
        "name": "Volet Chambre",
        "category": "cl",
        "dps_status": {"percent_control": 50},
    }
    assert classify_device(cl_dev) == "cover"


def test_dp20_disambiguation_plug_vs_bulb():
    """Verify that DP 20 integer does not trigger light classification."""
    plug = {
        "name": "Prise Connectée",
        "dps_status": {"1": True, "20": 2315},  # 231.5 V
    }
    assert classify_device(plug) == "switch"

    bulb = {
        "name": "Ampoule RGB",
        "dps_status": {"20": True, "21": "white", "22": 1000},
    }
    assert classify_device(bulb) == "light"


def test_hsv_color_encoding_decoding():
    """Test bi-directional Tuya HSV color conversions."""
    # Format v2 (12 chars): H=180, S=100%, V=100%
    encoded_v2 = hs_to_tuya_hsv((180.0, 100.0), brightness=255, version=2)
    assert len(encoded_v2) == 12
    decoded_h, decoded_s = tuya_hsv_to_hs(encoded_v2)
    assert round(decoded_h) == 180
    assert round(decoded_s) == 100

    # Format v1 (14 chars)
    encoded_v1 = hs_to_tuya_hsv((240.0, 80.0), brightness=255, version=1)
    assert len(encoded_v1) == 14
    dec_h1, dec_s1 = tuya_hsv_to_hs(encoded_v1)
    assert round(dec_h1) == 240
    assert abs(dec_s1 - 80.0) < 1.0


def test_parse_device_capabilities_with_overrides():
    """Test capabilities parsing and user override handling."""
    raw_dev = {
        "id": "bf1234567890abcdef",
        "name": "Smart Device",
        "category": "dj",
        "icon_url": "smart/icon/bulb.png",
        "online": True,
        "dps_status": {
            "20": True,
            "21": "colour",
            "22": 800,
            "23": 500,
            "24": "007803e803e8",
        },
    }
    caps = parse_device_capabilities(raw_dev)
    assert caps["device_type"] == "light"
    assert caps["online"] is True
    assert caps["light_caps"]["supports_brightness"] is True
    assert caps["light_caps"]["supports_color"] is True
    assert caps["light_caps"]["supports_color_temp"] is True
    assert "https://images.tuyaeu.com" in caps["icon_url"]

    # Test with user override renaming and forced type
    overrides = {
        "bf1234567890abcdef": {
            "custom_name": "Lustre Salon",
            "forced_type": "light",
            "ip": "192.168.1.55",
        }
    }
    caps_over = parse_device_capabilities(raw_dev, user_overrides=overrides)
    assert caps_over["name"] == "Lustre Salon"
    assert caps_over["ip"] == "192.168.1.55"


def test_frontend_panel_file_exists():
    """Verify frontend panel script is present and non-empty."""
    panel_js = os.path.join(COMPONENT_DIR, "frontend", "domolink-tuya-panel.js")
    assert os.path.isfile(panel_js)
    assert os.path.getsize(panel_js) > 1000


def test_frontend_js_syntax():
    """Verify that domolink-tuya-panel.js has valid JavaScript syntax with node --check."""
    panel_js = os.path.join(COMPONENT_DIR, "frontend", "domolink-tuya-panel.js")
    result = subprocess.run(["node", "--check", panel_js], capture_output=True, text=True)
    assert result.returncode == 0, f"JS Syntax Error:\n{result.stderr}"


def test_is_private_lan_ip_filtering():
    """Verify strict detection of private LAN IPs vs public WAN IPs."""
    # Private RFC1918 IPs -> True
    assert is_private_lan_ip("192.168.1.50") is True
    assert is_private_lan_ip("192.168.0.1") is True
    assert is_private_lan_ip("10.0.0.12") is True
    assert is_private_lan_ip("172.16.0.5") is True

    # Public WAN IPs (Orange box, etc.) -> False
    assert is_private_lan_ip("80.215.210.27") is False
    assert is_private_lan_ip("80.215.138.41") is False
    assert is_private_lan_ip("8.8.8.8") is False

    # Special / Invalid -> False
    assert is_private_lan_ip("127.0.0.1") is False  # Loopback rejected
    assert is_private_lan_ip("0.0.0.0") is False
    assert is_private_lan_ip("") is False
    assert is_private_lan_ip(None) is False
    assert is_private_lan_ip("invalid_ip") is False


def test_send_command_device_offline_handling():
    """Verify send_command catches DEVICE_OFFLINE gracefully without uncaught exceptions."""
    class DummyClient:
        async def publish_dps(self, dev_id, dps):
            raise Exception("Tuya DP publish failed: DEVICE_OFFLINE Device offline")

    async def _test():
        client = tuya_api.TuyaOEMMobileClient(brand_key="smartlife", username="u", password="p")
        client._client = DummyClient()
        success = await client.send_command("offline_dev", [{"code": "1", "value": True}])
        assert success is False

    asyncio.run(_test())


def test_camera_entity_accent_matching():
    """Verify accent stripping and token matching for French camera names."""
    import re
    import unicodedata

    def _clean(s: str) -> str:
        s = unicodedata.normalize("NFD", s)
        s = "".join(c for c in s if unicodedata.category(c) != "Mn")
        return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")

    def match(dev_name, ha_entities):
        norm_name = _clean(dev_name)
        norm_tokens = set(norm_name.split("_")) - {"camera", "cam", "oem", "tuya"}
        for ent_id in ha_entities:
            ent_part = _clean(ent_id.replace("camera.", ""))
            ent_tokens = set(ent_part.split("_")) - {"camera", "cam", "tuya"}
            if norm_tokens and (norm_tokens.issubset(ent_tokens) or ent_tokens.issubset(norm_tokens) or len(norm_tokens & ent_tokens) >= 2):
                return ent_id
        return None

    ha_cams = [
        "camera.camera_exterieur_piscine",
        "camera.solar_wall_light_camera",
        "camera.entree_rochegude",
        "camera.camera_rochegude_chambre",
        "camera.camera_rochegude_salon",
        "camera.lampe_d_exterieur_intelligente_avec_camera",
        "camera.camera_rochegude_cuisine",
    ]

    assert match("Caméra extérieur Piscine", ha_cams) == "camera.camera_exterieur_piscine"
    assert match("Solar Wall Light Camera", ha_cams) == "camera.solar_wall_light_camera"
    assert match("Caméra Entrée Rochegude", ha_cams) == "camera.entree_rochegude"
    assert match("Caméra Rochegude Chambre", ha_cams) == "camera.camera_rochegude_chambre"
    assert match("Caméra Rochegude Salon", ha_cams) == "camera.camera_rochegude_salon"
    assert match("Lampe d'extérieur intelligente avec caméra", ha_cams) == "camera.lampe_d_exterieur_intelligente_avec_camera"
    assert match("Caméra Rochegude cuisine", ha_cams) == "camera.camera_rochegude_cuisine"


def test_brand_restricted_error_defined():
    """Verify TuyaOEMBrandRestrictedError is subclass of TuyaOEMError."""
    assert issubclass(tuya_api.TuyaOEMBrandRestrictedError, tuya_api.TuyaOEMError)
    err = tuya_api.TuyaOEMBrandRestrictedError("Brand restricted")
    assert "Brand restricted" in str(err)


def test_panel_contains_online_offline_filter_toggles():
    """Verify domolink-tuya-panel.js includes interactive online/offline toggle filter logic."""
    panel_js = os.path.join(COMPONENT_DIR, "frontend", "domolink-tuya-panel.js")
    with open(panel_js, "r", encoding="utf-8") as f:
        code = f.read()

    assert "stat-filter-online" in code
    assert "stat-filter-offline" in code
    assert "_showOnline" in code
    assert "_showOffline" in code


def test_udp_discovery_packet_decode():
    """Verify decrypt_udp_packet handles raw JSON (port 6666) and AES-128-ECB (port 6667)."""
    # 1. Raw JSON (protocol 3.1 UDP broadcast on port 6666)
    raw_json = b'{"ip":"192.168.1.42","gwId":"bf_device_test_1","active":2,"ablilty":0,"mode":0,"encrypt":true,"productKey":"key123","version":"3.1"}'
    parsed = tuya_local.decrypt_udp_packet(raw_json)
    assert parsed is not None
    assert parsed["ip"] == "192.168.1.42"
    assert parsed["gwId"] == "bf_device_test_1"
    assert parsed["version"] == "3.1"

    # 2. Invalid or too short packet
    assert tuya_local.decrypt_udp_packet(b"too_short") is None


def test_tuya_local_device_encrypt_decrypt_roundtrip():
    """Verify TuyaLocalDevice encryption and decryption roundtrip for protocol 3.3 and 3.1."""
    dev_33 = tuya_local.TuyaLocalDevice(
        device_id="bf_switch_cuisine",
        ip="192.168.1.80",
        local_key="1234567890123456",
        version="3.3",
    )
    payload_dict = {"devId": "bf_switch_cuisine", "dps": {"1": True, "2": 50}}
    enc = dev_33._encrypt_payload(payload_dict)
    assert enc.startswith(b"3.3")

    # Pack into Tuya binary frame
    frame = dev_33._pack_message(0x07, enc)
    assert len(frame) > 30

    # Decrypt
    decrypted = dev_33._decrypt_payload(frame)
    assert decrypted is not None
    assert decrypted.get("devId") == "bf_switch_cuisine"
    assert decrypted.get("dps") == {"1": True, "2": 50}

    # Protocol 3.1
    dev_31 = tuya_local.TuyaLocalDevice(
        device_id="bf_switch_31",
        ip="192.168.1.81",
        local_key="1234567890123456",
        version="3.1",
    )
    enc_31 = dev_31._encrypt_payload(payload_dict)
    assert enc_31 == b'{"devId":"bf_switch_cuisine","dps":{"1":true,"2":50}}'


def test_dp_schema_parsing_and_coercion():
    """Verify parsing Tuya product schema with bool, value, enum types and value constraints."""
    raw_schema = [
        {
            "id": 1,
            "code": "switch_led",
            "name": "Interrupteur Principal",
            "mode": "rw",
            "type": "bool",
            "property": {},
        },
        {
            "id": 2,
            "code": "bright_value",
            "name": "Luminosité",
            "mode": "rw",
            "type": "value",
            "property": {"min": 10, "max": 1000, "scale": 1, "step": 10, "unit": "%"},
        },
        {
            "id": 3,
            "code": "work_mode",
            "name": "Mode d'éclairage",
            "mode": "rw",
            "type": "enum",
            "property": {"range": ["white", "colour", "scene", "music"]},
        },
        {
            "id": 4,
            "code": "temp_current",
            "name": "Température Ambiante",
            "mode": "ro",
            "type": "value",
            "property": {"min": -200, "max": 600, "scale": 1, "step": 1, "unit": "°C"},
        },
    ]

    specs = dp_schema.parse_dp_schema(raw_schema)
    assert "1" in specs and "switch_led" in specs
    assert specs["1"].name == "Interrupteur Principal"
    assert specs["1"].writable is True

    # Check scaled value formatting
    bright_spec = specs["2"]
    assert bright_spec.min == 10.0
    assert bright_spec.max == 1000.0
    assert bright_spec.scale == 1
    # raw 500 with scale 1 -> 50.0
    assert bright_spec.format_value(500) == 50.0
    # user setting 50.0 -> raw 500
    assert bright_spec.coerce_to_raw(50.0) == 500
    # clamp out of bounds (> 1000)
    assert bright_spec.coerce_to_raw(150.0) == 1000
    # clamp out of bounds (< 10)
    assert bright_spec.coerce_to_raw(0.0) == 10

    # Enum
    mode_spec = specs["3"]
    assert mode_spec.dp_type == "enum"
    assert "scene" in mode_spec.range_options
    assert mode_spec.coerce_to_raw("SCENE") == "scene"  # Case-insensitive recovery

    # Read-only
    temp_spec = specs["4"]
    assert temp_spec.writable is False
    assert temp_spec.readable is True


def test_parse_device_capabilities_with_schema():
    """Verify parse_device_capabilities prioritizes official product schema over hardcoded rules."""
    dev_data = {
        "id": "bf_light_schema_test",
        "name": "Lampe Test",
        "category": "dj",
        "dps_status": {"1": True, "2": 800, "3": "colour"},
        "schema_info": [
            {
                "id": 1,
                "code": "switch_led",
                "name": "Alimentation Plafonnier",
                "mode": "rw",
                "type": "bool",
            },
            {
                "id": 2,
                "code": "bright_value",
                "name": "Intensité",
                "mode": "rw",
                "type": "value",
                "property": {"min": 10, "max": 1000, "scale": 1, "unit": "%"},
            },
            {
                "id": 3,
                "code": "work_mode",
                "name": "Ambiance",
                "mode": "rw",
                "type": "enum",
                "property": {"range": ["white", "colour"]},
            },
        ],
    }

    caps = parse_device_capabilities(dev_data)
    assert caps["device_type"] == "light"
    parsed_dps = caps["parsed_dps"]
    assert "1" in parsed_dps
    assert parsed_dps["1"].name == "Alimentation Plafonnier"
    assert parsed_dps["2"].name == "Intensité"
    assert parsed_dps["2"].value == 80.0  # scaled
    assert parsed_dps["3"].name == "Ambiance"
    assert "schema_specs" in caps


def test_lan_resolver_normalize_mac():
    """Verify MAC normalization handles various formats."""
    assert lan_resolver.normalize_mac("D8:F1:5B:12:34:56") == "d8f15b123456"
    assert lan_resolver.normalize_mac("d8-f1-5b-12-34-56") == "d8f15b123456"
    assert lan_resolver.normalize_mac("D8F15B123456") == "d8f15b123456"
    assert lan_resolver.normalize_mac("") == ""
    assert lan_resolver.normalize_mac(None) == ""


def test_platforms_include_number_and_select():
    """Verify const.py defines number and select platforms for schema DPs."""
    const_spec = importlib.util.spec_from_file_location(
        "const",
        os.path.join(COMPONENT_DIR, "const.py"),
    )
    const = importlib.util.module_from_spec(const_spec)
    const_spec.loader.exec_module(const)
    assert "number" in const.PLATFORMS
    assert "select" in const.PLATFORMS
    assert "lock" in const.PLATFORMS
    assert "button" in const.PLATFORMS
    assert const.VERSION == "3.2.10"


def test_konyks_keypad_msp_classified_as_security_not_pet() -> None:
    """Konyks smart lock keypad using Tuya category 'msp' is classified as security, not pet."""
    assert dp_registry.classify_device({"name": "Clavier Porte", "category": "msp", "dps": {}}) == "security"
    assert dp_registry.classify_device({"name": "Litière Chat", "category": "msp", "dps": {}}) == "pet"



def test_tinytuya_local_device_integration():
    """Verify TuyaLocalDevice instantiates tinytuya Device for protocol 3.4/3.5 support."""
    dev_34 = tuya_local.TuyaLocalDevice(
        device_id="bf_v34_device",
        ip="192.168.1.150",
        local_key="abcdef0123456789",
        version="3.4",
    )
    assert dev_34._tt_dev is not None
    assert dev_34._tt_dev.id == "bf_v34_device"
    assert dev_34._tt_dev.version == 3.4

    dev_35 = tuya_local.TuyaLocalDevice(
        device_id="bf_v35_device",
        ip="192.168.1.151",
        local_key="abcdef0123456789",
        version="3.5",
    )
    assert dev_35._tt_dev is not None
    assert dev_35._tt_dev.version == 3.5

    # Push listener lifecycle
    dev_34.close()
    assert dev_34._push_running is False


def test_diagnostics_redacts_sensitive_keys():
    """Verify diagnostics module defines redaction for passwords, secrets, and local_keys."""
    diag_spec = importlib.util.spec_from_file_location(
        "diagnostics",
        os.path.join(COMPONENT_DIR, "diagnostics.py"),
    )
    diag = importlib.util.module_from_spec(diag_spec)
    diag_spec.loader.exec_module(diag)
    assert "local_key" in diag.TO_REDACT
    assert "password" in diag.TO_REDACT
    assert "secret" in diag.TO_REDACT


def test_panel_contains_export_button():
    """Verify domolink-tuya-panel.js includes technical sheet export logic."""
    panel_js = os.path.join(COMPONENT_DIR, "frontend", "domolink-tuya-panel.js")
    with open(panel_js, "r", encoding="utf-8") as f:
        code = f.read()
    assert "btn-export-device" in code
    assert "_exportDeviceCard" in code
    assert "fiche_technique.json" in code


def test_panel_contains_room_filter():
    """Verify domolink-tuya-panel.js includes room dropdown filter."""
    panel_js = os.path.join(COMPONENT_DIR, "frontend", "domolink-tuya-panel.js")
    with open(panel_js, "r", encoding="utf-8") as f:
        code = f.read()
    assert "_selectedRoom" in code
    assert "select-room-filter" in code
    assert "room-select" in code


def test_config_flow_has_dhcp_step():
    """Verify config_flow.py contains async_step_dhcp handler."""
    cfg_flow_path = os.path.join(COMPONENT_DIR, "config_flow.py")
    with open(cfg_flow_path, "r", encoding="utf-8") as f:
        code = f.read()
    assert "async_step_dhcp" in code
    assert "already_configured" in code


def test_coordinator_has_listener_property():
    """Verify coordinator.py has _listener property backward compatibility."""
    coord_path = os.path.join(COMPONENT_DIR, "coordinator.py")
    with open(coord_path, "r", encoding="utf-8") as f:
        code = f.read()
    assert "def _listener(" in code


def test_tuya_local_is_connected_and_private_ip():
    """Verify tuya_local defines is_private_lan_ip and is_connected property."""
    import tuya_local
    assert hasattr(tuya_local, "is_private_lan_ip")
    assert tuya_local.is_private_lan_ip("192.168.1.50") is True
    assert tuya_local.is_private_lan_ip("80.215.1.1") is False
    dev = tuya_local.TuyaLocalDevice("test_id", "192.168.1.50", "key123")
    assert dev.is_connected is True
    dev_wan = tuya_local.TuyaLocalDevice("test_id", "80.215.1.1", "key123")
    assert dev_wan.is_connected is False


def test_lan_resolver_has_status_and_info_methods():
    """Verify LanResolver provides both get_device_lan_info and get_device_lan_status."""
    lr_path = os.path.join(COMPONENT_DIR, "lan_resolver.py")
    with open(lr_path, "r", encoding="utf-8") as f:
        code = f.read()
    assert "def get_device_lan_info(" in code
    assert "def get_device_lan_status(" in code


def test_amicura_litter_box_classification_and_caps():
    """Verify Amicura 65L / Tuya msp smart cat litter box classification and DP parsing."""
    msp_dev = {
        "id": "litter_001",
        "category": "msp",
        "name": "Amicura Cura 65L",
        "dps_status": {
            "auto_clean": True,
            "delay_clean_time": 5,
            "cat_weight": 4350,
            "excretion_times_day": 3,
            "excretion_time_day": 42,
            "manual_clean": False,
            "pour_sand": False,
            "smooth_sand": False,
            "deodorization": True,
            "child_lock": False,
            "trash_status": False,
            "status": "standby",
            "fault": 0,
        },
    }
    assert classify_device(msp_dev) == "pet"
    caps = parse_device_capabilities(msp_dev)
    assert caps["device_type"] == "pet"
    assert caps["pet_caps"]["clean_dp"] == "manual_clean"
    assert caps["pet_caps"]["auto_clean_dp"] == "auto_clean"
    assert caps["pet_caps"]["empty_dp"] == "pour_sand"
    assert caps["pet_caps"]["level_dp"] == "smooth_sand"
    assert caps["pet_caps"]["weight_dp"] == "cat_weight"
    assert caps["pet_caps"]["bin_full_dp"] == "trash_status"
    assert caps["parsed_dps"]["cat_weight"].unit == "kg"
    assert caps["parsed_dps"]["cat_weight"].scale == 0.001

    lan_dev = {
        "id": "litter_002",
        "name": "Litière Amicura 65L",
        "dps_status": {
            "4": True,
            "5": 10,
            "6": 3800,
            "7": 2,
            "8": 30,
            "9": False,
            "16": True,
            "17": True,
            "24": "standby",
            "101": False,
            "102": False,
        },
    }
    assert classify_device(lan_dev) == "pet"
    lan_caps = parse_device_capabilities(lan_dev)
    assert lan_caps["pet_caps"]["clean_dp"] == "9"
    assert lan_caps["pet_caps"]["auto_clean_dp"] == "4"
    assert lan_caps["pet_caps"]["empty_dp"] == "101"
    assert lan_caps["pet_caps"]["level_dp"] == "102"

    # With schema (e.g. Konyks litter box where 101=Sécurité enfant, 102=Upload roller state ro)
    konyks_litter = {
        "id": "litter_konyks",
        "name": "Litière",
        "dps_status": {"4": True, "9": False, "101": False, "102": "true"},
        "schema_info": [
            {"id": 4, "code": "switch_4", "name": "Interrupteur", "mode": "rw", "type": "bool"},
            {"id": 9, "code": "manual_clean", "name": "Nettoyage manuel", "mode": "rw", "type": "bool"},
            {"id": 101, "code": "child_lock", "name": "Sécurité enfant", "mode": "rw", "type": "bool"},
            {"id": 102, "code": "upload_roller_state", "name": "Upload roller state", "mode": "ro", "type": "raw"},
        ],
    }
    k_caps = parse_device_capabilities(konyks_litter)
    assert k_caps["pet_caps"]["clean_dp"] == "9"
    assert k_caps["pet_caps"]["child_lock_dp"] == "101"
    assert k_caps["pet_caps"]["empty_dp"] is None
    assert k_caps["pet_caps"]["level_dp"] is None


def test_universal_tuya_categories_classification():
    """Verify classification & DP parsing for pool, irrigation, lock, radar, air quality, appliance, and EV."""
    pool_dev = {
        "id": "pool_001",
        "category": "szj",
        "name": "Sonde Piscine Solaire",
        "dps_status": {"ph": 725, "orp": 680, "tds": 420, "cl": 12, "water_temp": 265},
    }
    assert classify_device(pool_dev) == "sensor"
    assert parse_device_capabilities(pool_dev)["parsed_dps"]["ph"].scale == 0.01

    irr_dev = {"id": "irr_001", "category": "sfkzq", "name": "Arrosage Jardin", "dps_status": {"switch": True, "water_total": 120}}
    assert classify_device(irr_dev) == "irrigation"

    lock_dev = {"id": "lock_001", "category": "ms", "name": "Serrure Entrée", "dps_status": {"residual_electricity": 85, "lock_motor_state": False}}
    assert classify_device(lock_dev) == "security"

    radar_dev = {"id": "rad_001", "category": "hps", "name": "Radar Présence", "dps_status": {"presence_state": "presence", "target_dis_closest": 150}}
    assert classify_device(radar_dev) == "security"
    assert parse_device_capabilities(radar_dev)["parsed_dps"]["target_dis_closest"].unit == "m"

    air_dev = {"id": "air_001", "category": "co2bj", "name": "Capteur Air Salon", "dps_status": {"co2_value": 650, "pm25_value": 12}}
    assert classify_device(air_dev) == "sensor"

    hood_dev = {"id": "app_001", "category": "yyj", "name": "Hotte Cuisine", "dps_status": {"switch": True, "hood_light": True}}
    assert classify_device(hood_dev) == "appliance"

    ev_dev = {"id": "ev_001", "category": "cdz", "name": "Borne Voiture", "dps_status": {"charge_switch": True, "energy_once": 1450}}
    assert classify_device(ev_dev) == "ev"


def test_panel_contains_universal_categories():
    """Verify domolink-tuya-panel.js includes pet, irrigation, lock, appliance, and ev filters and options."""
    panel_js = os.path.join(COMPONENT_DIR, "frontend", "domolink-tuya-panel.js")
    with open(panel_js, "r", encoding="utf-8") as f:
        code = f.read()
    for cat in ("pet", "irrigation", "lock", "appliance", "ev"):
        assert f'data-cat="{cat}"' in code
        assert f'value="{cat}"' in code
    assert "btn-pet-action" in code
    assert "ctrl-pet-toggle" in code
    assert "btn-copy-diag" in code
    assert "_copyDeviceDiagnostic" in code
    assert "data-enum-val" in code


def test_petsafe_smartspin_enum_clean_and_dps():
    """Verify PetSafe SmartSpin ScoopFree (wf_ble_msp) detects enum DP 106 clean cycle and preserves DP 101/102."""
    petsafe = {
        "id": "bfe5e60ba13c5a235aaqpo",
        "category": "msp",
        "name": "Litière Salon",
        "product_name": "wf_ble_msp",
        "dps_status": {
            "4": True,
            "5": 7,
            "7": 0,
            "10": False,
            "16": False,
            "22": 0,
            "24": "standby",
            "101": 48,
            "102": "ADwOAg==",
            "103": False,
            "106": "standby",
            "107": "finish_clean",
            "111": True,
        },
        "schema": [
            {"id": 4, "code": "auto_clean", "name": "Auto clean", "mode": "rw", "type": "obj", "property": {"type": "bool"}},
            {"id": 101, "code": "motor_current", "name": "Courant", "mode": "ro", "type": "obj", "property": {"type": "value", "min": 0, "max": 999, "step": 1, "unit": "mA"}},
            {"id": 102, "code": "cat_duration_weight", "name": "Cat duration weight", "mode": "ro", "type": "raw"},
            {"id": 103, "code": "child_lock", "name": "Sécurité enfant", "mode": "rw", "type": "obj", "property": {"type": "bool"}},
            {"id": 106, "code": "clean", "name": "Cycle nettoyage", "mode": "rw", "type": "obj", "property": {"type": "enum", "range": ["standby", "cleaning", "pause"]}},
            {"id": 107, "code": "history_record", "name": "History record", "mode": "ro", "type": "obj", "property": {"type": "enum", "range": ["enter", "done", "finish_clean", "garbage_full"]}},
            {"id": 111, "code": "deodorizer_box", "name": "Deodorizer box", "mode": "rw", "type": "obj", "property": {"type": "bool"}},
        ],
    }
    caps = parse_device_capabilities(petsafe)
    assert caps["device_type"] == "pet"
    pc = caps["pet_caps"]
    assert pc["clean_dp"] == "106"
    assert pc["clean_type"] == "enum"
    assert pc["clean_start_val"] == "cleaning"
    assert pc["clean_pause_val"] == "pause"
    assert pc["clean_stop_val"] == "standby"
    assert pc["auto_clean_dp"] == "4"
    assert pc["deodorize_dp"] == "111"
    assert pc["child_lock_dp"] == "103"
    assert pc["history_dp"] == "107"
    assert pc["empty_dp"] is None
    assert pc["level_dp"] is None
    assert caps["parsed_dps"]["101"].dp_type != "bool"
    assert caps["parsed_dps"]["102"].dp_type != "bool"


def test_real_camera_and_sensor_scale_and_labels():
    """Verify real Tuya camera (sp), security (qt), and cover (clkg) scale guards and FR labels."""
    solar_cam = {
        "id": "bf724a6fc110826c783xqv",
        "category": "sp",
        "name": "Solar Wall Light Camera",
        "dps_status": {"105": False, "110": 5, "124": "ir_mode", "138": False, "145": 100, "150": True, "159": False, "170": False},
        "schema": [
            {"id": 110, "code": "sd_status", "name": "SD状态", "mode": "ro", "type": "obj", "property": {"type": "value", "min": 1, "max": 5, "scale": 1, "step": 1}},
            {"id": 124, "code": "nightvision_mode", "name": "夜视模式", "mode": "rw", "type": "obj", "property": {"type": "enum", "range": ["ir_mode", "color_mode"]}},
            {"id": 138, "code": "floodlight_switch", "name": "照明开关", "mode": "rw", "type": "obj", "property": {"type": "bool"}},
            {"id": 145, "code": "wireless_electricity", "name": "电池电量", "mode": "ro", "type": "obj", "property": {"type": "value", "min": 0, "max": 100, "scale": 1, "step": 1}},
            {"id": 150, "code": "record_switch", "name": "录像开关", "mode": "rw", "type": "obj", "property": {"type": "bool"}},
            {"id": 159, "code": "siren_switch", "name": "警笛开关", "mode": "rw", "type": "obj", "property": {"type": "bool"}},
        ],
    }
    cam_caps = parse_device_capabilities(solar_cam)
    assert cam_caps["parsed_dps"]["145"].value == 100
    assert cam_caps["parsed_dps"]["145"].unit == "%"
    assert cam_caps["parsed_dps"]["110"].value == 5
    assert cam_caps["parsed_dps"]["138"].name == "Projecteur / Éclairage"
    assert cam_caps["parsed_dps"]["150"].name == "Enregistrement SD"
    assert cam_caps["parsed_dps"]["159"].name == "Sirène"
    assert cam_caps["camera_caps"]["floodlight_dp"] == "138"
    assert cam_caps["camera_caps"]["nightvision_dp"] == "124"
    assert cam_caps["camera_caps"]["battery_dp"] == "145"

    qt_sensor = {
        "id": "2106585098f4abfdbee0",
        "category": "qt",
        "name": "Détecteur Premier",
        "dps_status": {"101": "0x03", "103": 20},
        "schema": [
            {"id": 101, "code": "control", "name": "控制", "mode": "ro", "type": "obj", "property": {"type": "enum", "range": ["0x03", "0x04"]}},
            {"id": 103, "code": "battery", "name": "电池", "mode": "ro", "type": "obj", "property": {"type": "value", "min": 0, "max": 100, "scale": 1, "step": 1}},
        ],
    }
    qt_caps = parse_device_capabilities(qt_sensor)
    assert qt_caps["parsed_dps"]["101"].name == "État / Contrôle"
    assert qt_caps["parsed_dps"]["103"].value == 20
    assert qt_caps["parsed_dps"]["103"].unit == "%"

    strip = {
        "id": "bf6fe360ee2bd42d46pjub",
        "category": "pc",
        "name": "LSC Prise Multiple",
        "dps_status": {"10": 0, "11": 0, "25": 2960},
        "schema": [
            {"id": 10, "code": "countdown_2", "name": "开关2倒计时", "mode": "rw", "type": "obj", "property": {"type": "value", "min": 0, "max": 86400, "step": 1, "unit": "s"}},
            {"id": 11, "code": "countdown_3", "name": "开关3倒计时", "mode": "rw", "type": "obj", "property": {"type": "value", "min": 0, "max": 86400, "step": 1, "unit": "s"}},
            {"id": 25, "code": "electricity_coe", "name": "电量校准系数", "mode": "ro", "type": "obj", "property": {"type": "value", "min": 0, "max": 1000000, "step": 1}},
        ],
    }
    strip_caps = parse_device_capabilities(strip)
    assert strip_caps["parsed_dps"]["10"].name == "Minuteur 2"
    assert strip_caps["parsed_dps"]["11"].name == "Minuteur 3"
    assert strip_caps["parsed_dps"]["25"].name == "Coeff. énergie (usine)"











