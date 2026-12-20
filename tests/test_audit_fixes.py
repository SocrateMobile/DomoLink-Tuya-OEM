"""Unit tests verifying DomoLink Tuya OEM v2.4.0 audit fixes."""
from __future__ import annotations

import ast
import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
COMP_DIR = REPO_ROOT / "custom_components" / "domolink_tuya_oem"
if str(COMP_DIR) not in sys.path:
    sys.path.insert(0, str(COMP_DIR))


def test_version_matches_manifest() -> None:
    """const.VERSION must match manifest.json version."""
    manifest = json.loads((COMP_DIR / "manifest.json").read_text(encoding="utf-8"))
    const_src = (COMP_DIR / "const.py").read_text(encoding="utf-8")
    assert f'VERSION = "{manifest["version"]}"' in const_src


def test_config_flow_no_duplicate_options_flow_and_valid_dhcp() -> None:
    """config_flow.py must define TuyaOEMOptionsFlow once and async_step_dhcp must always return."""
    src = (COMP_DIR / "config_flow.py").read_text(encoding="utf-8")
    tree = ast.parse(src)

    options_classes = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "TuyaOEMOptionsFlow"
    ]
    assert len(options_classes) == 1

    dhcp_funcs = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_step_dhcp"
    ]
    assert len(dhcp_funcs) == 1
    dhcp_fn = dhcp_funcs[0]
    # Final statement in async_step_dhcp must be a Return
    assert isinstance(dhcp_fn.body[-1], ast.Return)


def test_translations_have_local_manual_and_generic_brand_restricted() -> None:
    """strings.json and translations must include local_manual and non-Lidl-only brand_restricted."""
    for rel in ("strings.json", "translations/fr.json", "translations/en.json"):
        data = json.loads((COMP_DIR / rel).read_text(encoding="utf-8"))
        assert "local_manual" in data["config"]["step"], f"Missing local_manual in {rel}"
        br_msg = data["config"]["error"]["brand_restricted"]
        assert "Konyks" in br_msg, f"brand_restricted should mention Konyks in {rel}"


def test_tuya_local_poll_native_failure_returns_empty_not_cached() -> None:
    """_poll_native must return {} on failure instead of stale self.dps."""
    import tuya_local

    dev = tuya_local.TuyaLocalDevice(
        device_id="dev1234567890",
        ip="192.0.2.1",  # TEST-NET unreachable
        local_key="1234567890123456",
        version="3.3",
        port=1,
    )
    dev.dps = {"1": True}
    res = dev._poll_native()
    assert res == {}
    assert hasattr(dev, "_io_lock")


def test_lan_resolver_prevents_concurrent_scans() -> None:
    """LanResolver must skip concurrent or cooldown-throttled scans."""
    import lan_resolver

    coord = SimpleNamespace(
        hass=None,
        devices={"d1": {"id": "d1", "local_key": "1234567890123456"}},
        data=None,
        local_devices={},
    )
    resolver = lan_resolver.LanResolver(coord)
    # get_device_lan_info must not crash when coordinator.data is None
    info = resolver.get_device_lan_info("d1")
    assert info["device_id"] == "d1"

    async def _run() -> None:
        # Simulate already locked resolver
        async with resolver._resolve_lock:
            res = await resolver.async_resolve_missing_ips(force=True)
            assert res == 0
        # Simulate recent scan within cooldown
        resolver._last_scan_ts = 10**12
        res_cool = await resolver.async_resolve_missing_ips(force=False)
        assert res_cool == 0

    asyncio.run(_run())


def test_diagnostics_redacts_sensitive_fields_and_handles_none_data() -> None:
    """diagnostics must redact username/client_id/rtsp_url and handle coordinator.data=None."""
    import diagnostics

    entry = SimpleNamespace(
        entry_id="e1",
        version=1,
        domain="domolink_tuya_oem",
        title="Test",
        data={
            "username": "user@example.com",
            "password": "secret_password",
            "client_id": "my_client_id",
            "secret": "my_secret",
            "rtsp_url": "rtsp://admin:pass@192.168.1.50/stream",
        },
    )
    coord = SimpleNamespace(data=None)
    hass = SimpleNamespace(data={"domolink_tuya_oem": {"e1": {"coordinator": coord, "brand_name": "Konyks", "mode": "mobile"}}})

    diag = asyncio.run(diagnostics.async_get_config_entry_diagnostics(hass, entry))
    assert diag["devices_count"] == 0
    for sensitive in ("username", "password", "client_id", "secret", "rtsp_url"):
        assert diag["entry"]["data"][sensitive] == "***REDACTED***"


def test_api_ws_security_and_panel_mobile_menu() -> None:
    """Verify require_admin decorators, no raw local_key in api.py, and mobile menu in panel JS."""
    api_src = (COMP_DIR / "api.py").read_text(encoding="utf-8")
    assert '"local_key": dev.get("local_key")' not in api_src
    assert '"masked_local_key": masked_key' in api_src
    assert api_src.count("@websocket_api.require_admin") >= 4

    js_src = (COMP_DIR / "frontend" / "domolink-tuya-panel.js").read_text(encoding="utf-8")
    assert "hass-toggle-menu" in js_src
    assert "onerror=" not in js_src
    assert "dev.local_key" not in js_src


def test_oem_profiles_have_app_keys() -> None:
    """Every built-in OEM profile must include a decoded 32-char app_key, client_id, secret, and cert_sha256."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("domolink_tuya_oem_const", COMP_DIR / "const.py")
    assert spec and spec.loader
    const_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(const_mod)
    for brand in (
        "smartlife",
        "tuya",
        "thanks",
        "lidlhome",
        "lsc",
        "nedis",
        "calex",
        "konyks",
        "avidsen",
        "woox",
        "denver",
        "princess",
        "klarstein",
    ):
        prof = const_mod.OEM_PROFILES[brand]
        assert len(prof["client_id"]) == 20, brand
        assert len(prof["secret"]) == 32, brand
        assert len(prof["app_key"]) == 32, brand
        assert prof["app_key"] != prof["client_id"], brand
        assert len(prof["cert_sha256"]) == 64, brand


def test_issue1_litter_box_termo_lock_classification() -> None:
    """Issue #1: cat litter box must not be classified as camera; Termo -> sensor; Lock -> security."""
    import dp_registry

    litter = {
        "name": "Litière",
        "category": "",
        "dps_status": {"101": True, "105": False, "115": 12, "134": True},
    }
    assert dp_registry.classify_device(litter) != "camera"

    termo = {
        "name": "Termo Buanderie",
        "category": "",
        "dps_status": {"1": 215, "2": 58},
    }
    assert dp_registry.classify_device(termo) == "sensor"

    lock = {"name": "Serrure Porte", "category": "", "dps_status": {}}
    assert dp_registry.classify_device(lock) == "security"

    keypad = {"name": "Clavier Porte", "category": "", "dps_status": {}}
    assert dp_registry.classify_device(keypad) == "security"

    bridge = {"name": "G30 Wi-Fi Bridge", "category": "", "dps_status": {}}
    assert dp_registry.classify_device(bridge) == "sensor"


def test_tuya_api_reads_datapointinfo_and_dp_get() -> None:
    """tuya_api must extract dataPointInfo.dps, ref.info.my.list schemas, room map, and query tuya.m.device.dp.get."""
    src = (COMP_DIR / "tuya_api.py").read_text(encoding="utf-8")
    assert 'obj.get("dataPointInfo")' in src
    assert '"tuya.m.device.dp.get"' in src
    assert '"gwId": device_id' in src
    assert '"tuya.m.device.ref.info.my.list"' in src
    assert '"m.life.group.room.map.get"' in src
    assert "gateway_id=gw_id" in src


def test_empty_account_does_not_relogin_twice() -> None:
    """A fresh session with 0 paired devices must not force a second login (avoids REQUEST_TOO_FREQUENTLY)."""
    import importlib.util
    import time
    import types

    pkg = types.ModuleType("domolink_tuya_oem_testpkg")
    pkg.__path__ = [str(COMP_DIR)]
    sys.modules["domolink_tuya_oem_testpkg"] = pkg

    spec = importlib.util.spec_from_file_location("domolink_tuya_oem_testpkg.tuya_api", COMP_DIR / "tuya_api.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["domolink_tuya_oem_testpkg.tuya_api"] = mod
    spec.loader.exec_module(mod)

    client = mod.TuyaOEMMobileClient("calex", "user@example.com", "secret", "33")
    fake_inner = MagicMock()
    fake_inner._call = AsyncMock(return_value={"result": []})
    fake_inner.get_local_keys = AsyncMock(return_value=[])
    client._client = fake_inner
    client.session_data = SimpleNamespace(sid="sid123", uid="uid123", endpoint="https://a1.tuyaeu.com/api.json")
    client._last_login_ts = time.monotonic()
    client.login = AsyncMock(side_effect=AssertionError("Must not re-login on a fresh empty account"))

    tuya_mobile_stub = types.ModuleType("tuya_mobile")
    pw_stub = types.ModuleType("tuya_mobile.password_client")
    pw_stub._walk = lambda x: []
    sys.modules.setdefault("tuya_mobile", tuya_mobile_stub)
    sys.modules.setdefault("tuya_mobile.password_client", pw_stub)

    devs = asyncio.run(client.get_devices())
    assert devs == []
    client.login.assert_not_called()


def test_coordinator_auto_reloads_when_new_device_paired() -> None:
    """coordinator must schedule entry reload when a newly paired device appears after initial setup."""
    src = (COMP_DIR / "coordinator.py").read_text(encoding="utf-8")
    init_src = (COMP_DIR / "__init__.py").read_text(encoding="utf-8")
    flow_src = (COMP_DIR / "config_flow.py").read_text(encoding="utf-8")
    assert "_maybe_reload_for_new_devices" in src
    assert "async_reload(self.entry_id)" in src
    assert "entry_id=entry.entry_id" in init_src
    assert "mobile_clients_cache" in init_src
    assert "mobile_clients_cache" in flow_src


def test_dp_schema_obj_type_scaling_and_french_labels() -> None:
    """Tuya mobile schema type='obj' must read inner property.type, scale 180->18.0 & 587->58.7, and translate CJK labels."""
    import dp_schema

    schema = [
        {"id": 1, "code": "va_temperature", "name": "温度", "mode": "ro", "type": "obj", "property": {"type": "value", "scale": 1, "unit": "℃"}},
        {"id": 2, "code": "va_humidity", "name": "湿度", "mode": "ro", "type": "obj", "property": {"type": "value", "scale": 1, "unit": "%"}},
        {"id": 3, "code": "battery_state", "name": "电池电量状态", "mode": "ro", "type": "obj", "property": {"type": "enum", "range": ["low", "middle", "high"]}},
    ]
    specs = dp_schema.parse_dp_schema(schema)
    assert specs["1"].dp_type == "value"
    assert specs["1"].name == "Température"
    assert specs["1"].format_value(180) == 18.0
    assert specs["2"].dp_type == "value"
    assert specs["2"].name == "Humidité"
    assert specs["2"].format_value(587) == 58.7
    assert specs["3"].dp_type == "enum"
    assert specs["3"].name == "État batterie"


def test_v3_phase_b64_decoder_and_panel_widgets() -> None:
    """v3.0.0: Base64 phase decoder and cover/climate/light/lock/enum widgets must be present."""
    import base64
    import dp_schema

    # 235.0 V (0x092E), 1.500 A (0x0005DC), 352 W (0x000160)
    payload = base64.b64encode(bytes([0x09, 0x2E, 0x00, 0x05, 0xDC, 0x00, 0x01, 0x60])).decode("ascii")
    decoded = dp_schema.decode_tuya_phase_b64(payload)
    assert decoded == {"voltage_v": 235.0, "current_a": 1.5, "power_w": 352.0}

    panel_js = (COMP_DIR / "frontend" / "domolink-tuya-panel.js").read_text(encoding="utf-8")
    for marker in ("ctrl-cover-btn", "ctrl-climate-step", "ctrl-mode-pill", "ctrl-lock-unlock", "_decodeTuyaHsvHex", "_decodePhaseB64"):
        assert marker in panel_js, marker

    coord_src = (COMP_DIR / "coordinator.py").read_text(encoding="utf-8")
    assert "_apply_optimistic_dps" in coord_src
    assert 'dev["caps"] = parse_device_capabilities(dev, self.overrides)' in coord_src
    assert 'if d.get("online", True)' in coord_src

    api_src = (COMP_DIR / "tuya_api.py").read_text(encoding="utf-8")
    assert "_cached_product_refs" in api_src
    assert "_cached_meta_ts" in api_src





