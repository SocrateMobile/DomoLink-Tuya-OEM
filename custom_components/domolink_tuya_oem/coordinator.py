"""DataUpdateCoordinator for DomoLink Tuya OEM."""
from __future__ import annotations

import time

import asyncio
from datetime import timedelta
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .dp_registry import parse_device_capabilities
from .lan_resolver import LanResolver
from .tuya_api import TuyaOEMAuthError, TuyaOEMClient, TuyaOEMError, TuyaOEMMobileClient, is_private_lan_ip
from .tuya_local import TuyaLocalDevice, TuyaLocalDiscoveryListener, async_discover_devices

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}_overrides"


class TuyaOEMDataCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Coordinator to manage Tuya OEM device data updates (Local, Mobile or Cloud)."""

    def __init__(
        self,
        hass: HomeAssistant,
        brand_name: str,
        client: TuyaOEMClient | None = None,
        mobile_client: TuyaOEMMobileClient | None = None,
        local_device: TuyaLocalDevice | None = None,
        device_meta: dict[str, Any] | None = None,
        entry_id: str | None = None,
    ) -> None:
        """Initialize coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{brand_name}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.brand_name = brand_name
        self.client = client
        self.mobile_client = mobile_client
        self.local_device = local_device
        self.device_meta = device_meta or {}
        self.devices: dict[str, dict[str, Any]] = {}
        self.local_devices: dict[str, TuyaLocalDevice] = {}
        self.entry_id: str | None = entry_id
        self._initial_refresh_done: bool = False
        self._registered_device_ids: set[str] = set()
        self._reload_scheduled: bool = False
        domain_bucket = hass.data.setdefault(DOMAIN, {}) if hass and isinstance(getattr(hass, "data", None), dict) else {}
        if "overrides_store" not in domain_bucket:
            domain_bucket["overrides_store"] = Store[dict[str, Any]](hass, STORAGE_VERSION, STORAGE_KEY)
            domain_bucket["overrides_cache"] = {}
            domain_bucket["overrides_loaded"] = False
            domain_bucket["overrides_lock"] = asyncio.Lock()
        self._domain_bucket = domain_bucket
        self._store = domain_bucket["overrides_store"]
        self.overrides: dict[str, Any] = domain_bucket["overrides_cache"]
        self._overrides_loaded = bool(domain_bucket["overrides_loaded"])
        self._overrides_lock: asyncio.Lock = domain_bucket["overrides_lock"]
        self._ota_cache: dict[str, dict[str, Any]] = {}
        self._last_ota_scan_ts: float = 0.0
        self._ota_watch_tasks: dict[str, asyncio.Task[Any]] = {}
        self.lan_resolver = LanResolver(self)

        if local_device:
            self.local_devices[local_device.device_id] = local_device

    def _handle_local_device_discovered(self, dev_id: str, ip: str, version: str) -> None:
        """Handle device detected via UDP broadcast and automatically bind local LAN."""
        dev = self.devices.get(dev_id) or (self.data or {}).get(dev_id)
        if not dev:
            return
        local_key = dev.get("local_key")
        if not local_key:
            return
        self.lan_resolver._bind_device(dev_id, ip, local_key, version=version, method="udp")

    def _handle_local_device_push(self, dev_id: str, new_dps: dict[str, Any]) -> None:
        """Handle real-time unsolicited state push from Tuya local device."""
        if self.data and dev_id in self.data:
            self.data[dev_id].setdefault("dps_status", {}).update(new_dps)
            self.data[dev_id]["caps"] = parse_device_capabilities(self.data[dev_id], self.overrides)
            self.async_set_updated_data(self.data)

    async def async_start_local_discovery(self) -> None:
        """Start UDP listener and run multi-stage cascade LAN resolution."""
        self.lan_resolver.start_udp_listener()
        await self.lan_resolver.async_resolve_missing_ips()

    async def async_stop_local_discovery(self) -> None:
        """Stop background UDP listener and close all local connections."""
        self.lan_resolver.stop_udp_listener()
        for dev in list(self.local_devices.values()):
            try:
                dev.close()
            except Exception:
                pass

    async def async_auto_bind_lan_devices(self) -> None:
        """Scan local network to bind any known devices with local keys."""
        try:
            await self.lan_resolver.async_resolve_missing_ips(force=True)
        except Exception as e:
            _LOGGER.debug("Auto bind LAN scan notice: %s", e)

    def get_device_ota(self, device_id: str) -> dict[str, Any]:
        """Return cached OTA firmware status for a device."""
        return dict(
            self._ota_cache.get(
                device_id,
                {
                    "available": False,
                    "in_progress": False,
                    "current_version": None,
                    "target_version": None,
                    "module_type": 0,
                    "progress": None,
                    "status": "",
                    "desc": "",
                },
            )
        )

    async def async_check_ota(self, device_id: str | None = None) -> dict[str, dict[str, Any]]:
        """Check OTA firmware updates for one device or all online devices."""
        target_client = self.mobile_client or self.client
        if target_client is None or not hasattr(target_client, "get_device_ota"):
            return {}
        dev_ids = (
            [device_id]
            if device_id
            else [
                did
                for did, d in (self.data or {}).items()
                if isinstance(d, dict) and d.get("online", True)
            ]
        )
        results: dict[str, dict[str, Any]] = {}
        for did in dev_ids:
            try:
                info = await target_client.get_device_ota(did)
                prev = self._ota_cache.get(did) or {}
                # Preserve live progress if an active watch task is running and API still says in_progress
                if info.get("in_progress") and info.get("progress") is None and prev.get("progress") is not None:
                    info["progress"] = prev["progress"]
                self._ota_cache[did] = info
                results[did] = info
            except Exception as err:
                _LOGGER.debug("OTA check skipped for %s: %s", did, err)
        return results

    async def _async_watch_ota_progress(
        self,
        device_id: str,
        module_type: int,
        target_version: str | None,
    ) -> None:
        """Poll live OTA progress every 5s until completion/failure (max 10 min)."""
        target_client = self.mobile_client or self.client
        if target_client is None:
            return
        start_ts = time.monotonic()
        try:
            for step in range(120):
                await asyncio.sleep(5.0)
                elapsed = time.monotonic() - start_ts
                cur_cache = self.get_device_ota(device_id)

                # 1. Query live percentage & status code
                if hasattr(target_client, "get_device_ota_progress"):
                    prog_info = await target_client.get_device_ota_progress(device_id, module_type=module_type)
                    st_code = prog_info.get("status_code")
                    pct = prog_info.get("progress")
                    if pct is not None:
                        cur_cache["progress"] = pct
                    if st_code == 2:
                        cur_cache["in_progress"] = True
                        cur_cache["status"] = "upgrading"
                        self._ota_cache[device_id] = cur_cache
                    elif st_code == 3:
                        # Completed! Refresh final firmware version from OTA info
                        final_info = await target_client.get_device_ota(device_id)
                        final_info["in_progress"] = False
                        final_info["available"] = False
                        final_info["progress"] = 100
                        final_info["status"] = "completed"
                        if not final_info.get("current_version") and target_version:
                            final_info["current_version"] = target_version
                        self._ota_cache[device_id] = final_info
                        _LOGGER.info("OTA terminé avec succès sur %s (FW %s)", device_id, final_info.get("current_version"))
                        return
                    elif st_code in (4, 7):
                        cur_cache["in_progress"] = False
                        cur_cache["status"] = "failed"
                        if prog_info.get("error_msg"):
                            cur_cache["desc"] = prog_info["error_msg"]
                        self._ota_cache[device_id] = cur_cache
                        _LOGGER.warning("OTA échoué sur %s (code %s)", device_id, st_code)
                        return

                # 2. Every 10s (or after 15s) cross-check via get_device_ota to catch silent completion
                if step % 2 == 1 or elapsed >= 20.0:
                    try:
                        fresh = await target_client.get_device_ota(device_id)
                        if fresh.get("in_progress"):
                            if fresh.get("progress") is None and cur_cache.get("progress") is not None:
                                fresh["progress"] = cur_cache["progress"]
                            self._ota_cache[device_id] = fresh
                        elif elapsed >= 15.0:
                            # Device is no longer reporting status=2 (upgrading)
                            new_ver = fresh.get("current_version")
                            if (not fresh.get("available")) or (target_version and new_ver == target_version):
                                fresh["in_progress"] = False
                                fresh["available"] = False
                                fresh["progress"] = 100
                                fresh["status"] = "completed"
                                if not fresh.get("current_version") and target_version:
                                    fresh["current_version"] = target_version
                                self._ota_cache[device_id] = fresh
                                _LOGGER.info("OTA confirmé terminé sur %s (FW %s)", device_id, fresh.get("current_version"))
                                return
                            # Still available & not upgrading after 45s -> failed/aborted silently
                            if elapsed >= 45.0:
                                fresh["in_progress"] = False
                                fresh["status"] = "available"
                                self._ota_cache[device_id] = fresh
                                return
                    except Exception as err:
                        _LOGGER.debug("OTA watch cross-check error for %s: %s", device_id, err)

                # Smooth fallback indicator if API doesn't expose percentage yet
                if cur_cache.get("in_progress") and cur_cache.get("progress") is None:
                    self._ota_cache[device_id] = cur_cache

            # Timeout safety (10 min): never leave stuck on in_progress forever
            final_info = await target_client.get_device_ota(device_id)
            if not final_info.get("in_progress"):
                self._ota_cache[device_id] = final_info
            else:
                final_info["in_progress"] = False
                self._ota_cache[device_id] = final_info
        except asyncio.CancelledError:
            raise
        except Exception as err:
            _LOGGER.debug("OTA watch loop ended for %s: %s", device_id, err)
        finally:
            self._ota_watch_tasks.pop(device_id, None)

    async def async_trigger_ota(self, device_id: str, module_type: int | None = None) -> bool:
        """Launch OTA firmware upgrade on a Tuya device (+ live progress watch + KeepActive synergy)."""
        target_client = self.mobile_client or self.client
        if target_client is None or not hasattr(target_client, "trigger_device_ota"):
            return False
        cached = self.get_device_ota(device_id)
        m_type = int(module_type) if module_type is not None else int(cached.get("module_type") or 0)
        target_ver = cached.get("target_version")
        ok = await target_client.trigger_device_ota(device_id, module_type=m_type)
        if ok:
            cached["in_progress"] = True
            cached["progress"] = 0
            cached["status"] = "starting"
            self._ota_cache[device_id] = cached
            # Start background progress watcher (auto-detects % and completion)
            prev_task = self._ota_watch_tasks.pop(device_id, None)
            if prev_task and not prev_task.done():
                prev_task.cancel()
            if hasattr(self.hass, "async_create_task"):
                self._ota_watch_tasks[device_id] = self.hass.async_create_task(
                    self._async_watch_ota_progress(device_id, m_type, target_ver)
                )
            # Synergy with DomoLink KeepActive if installed
            try:
                ka_data = (self.hass.data or {}).get("domolink_keep_active")
                ota_mgr = ka_data.get("ota_manager") if isinstance(ka_data, dict) else None
                if ota_mgr is not None and hasattr(ota_mgr, "async_start_ota"):
                    await ota_mgr.async_start_ota(
                        f"tuya_{device_id}",
                        duration_minutes=20,
                        ping_interval=10,
                        ping_method="tuya_poll",
                        auto_triggered=True,
                    )
            except Exception as err:
                _LOGGER.debug("KeepActive synergy skipped for Tuya %s: %s", device_id, err)
        return ok

    async def _async_ensure_overrides(self) -> None:
        """Load persistent user overrides from disk (shared across entries)."""
        if self._overrides_loaded or self._domain_bucket.get("overrides_loaded"):
            self._overrides_loaded = True
            return
        async with self._overrides_lock:
            if not self._domain_bucket.get("overrides_loaded"):
                loaded = await self._store.async_load()
                if isinstance(loaded, dict):
                    self.overrides.update(loaded)
                self._domain_bucket["overrides_loaded"] = True
            self._overrides_loaded = True

    def find_linked_camera_entity(self, device_id: str, dev_name: str) -> str | None:
        """Find an existing functional camera entity in HA matching this Tuya camera."""
        if not self.hass:
            return None
        overrides = self.overrides.get(device_id, {})
        if overrides.get("linked_camera_entity"):
            return overrides["linked_camera_entity"]

        import unicodedata
        def _clean(s: str) -> str:
            s = unicodedata.normalize("NFD", s)
            s = "".join(c for c in s if unicodedata.category(c) != "Mn")
            return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")

        camera_entities = self.hass.states.async_entity_ids("camera")
        norm_name = _clean(dev_name)
        norm_tokens = set(norm_name.split("_")) - {"camera", "cam", "oem", "tuya"}

        for ent_id in camera_entities:
            # Skip domolink_tuya_oem own entities to avoid loop
            if ent_id.startswith(f"camera.{DOMAIN}") or ent_id.endswith(f"_{device_id}_camera") or ent_id == f"camera.{device_id}_camera":
                continue
            ent_part = _clean(ent_id.replace("camera.", ""))
            ent_tokens = set(ent_part.split("_")) - {"camera", "cam", "tuya"}
            if norm_tokens and (norm_tokens.issubset(ent_tokens) or ent_tokens.issubset(norm_tokens) or len(norm_tokens & ent_tokens) >= 2):
                return ent_id

        return None

    async def async_save_device_override(self, device_id: str, new_overrides: dict[str, Any]) -> None:
        """Save user customization (renaming, forced type, manual IP, RTSP URL) to persistent store."""
        await self._async_ensure_overrides()
        async with self._overrides_lock:
            current = self.overrides.setdefault(device_id, {})
            current.update(new_overrides)
            await self._store.async_save(self.overrides)
        # Apply immediately
        if self.data and device_id in self.data:
            if "ip" in new_overrides:
                self.data[device_id]["ip"] = new_overrides["ip"]
            if "rtsp_url" in new_overrides:
                self.data[device_id]["rtsp_url"] = new_overrides["rtsp_url"]
            caps = parse_device_capabilities(self.data[device_id], self.overrides)
            self.data[device_id]["caps"] = caps
            self.data[device_id]["name"] = caps["name"]
            self.data[device_id]["device_type"] = caps["device_type"]
            self.async_set_updated_data(self.data)

    def _maybe_reload_for_new_devices(self, devices_map: dict[str, dict[str, Any]]) -> None:
        """Auto-reload config entry when new devices are paired after initial setup (e.g. 0 -> N devices)."""
        current_ids = set(devices_map.keys())
        if not self._initial_refresh_done:
            self._registered_device_ids = current_ids
            self._initial_refresh_done = True
            return

        new_ids = current_ids - self._registered_device_ids
        if new_ids and self.entry_id and self.hass and not self._reload_scheduled:
            self._reload_scheduled = True
            self._registered_device_ids.update(new_ids)
            _LOGGER.info(
                "Nouvel(aux) appareil(s) détecté(s) pour %s (%d nouveau(x)) — rechargement automatique des entités HA.",
                self.brand_name,
                len(new_ids),
            )
            self.hass.async_create_task(self.hass.config_entries.async_reload(self.entry_id))

    @property
    def _listener(self) -> Any:
        """Backward compatible reference to the LAN resolver UDP listener."""
        return getattr(self.lan_resolver, "_listener", None)

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        """Fetch latest device states (Local LAN, Mobile Cloud or Developer Cloud)."""
        await self._async_ensure_overrides()

        # Start discovery listener once in background if not already started
        if getattr(self.lan_resolver, "_listener", None) is None and self.hass:
            self.hass.async_create_task(self.async_start_local_discovery())

        # --- 1. SINGLE LOCAL LAN MODE ---
        if self.local_device and not self.mobile_client and not self.client:
            try:
                dps = await self.local_device.async_poll_status()
                dev_id = self.local_device.device_id
                dev_data = {
                    "id": dev_id,
                    "name": self.device_meta.get("name", f"Appareil {dev_id[:6]}"),
                    "category": self.device_meta.get("category", ""),
                    "product_name": self.device_meta.get("product_name", f"{self.brand_name} (Local)"),
                    "dps_status": dps,
                    "online": True,
                    "lan_active": True,
                    "ip": self.local_device.ip,
                    "local_key": self.local_device.local_key.decode("utf-8") if isinstance(self.local_device.local_key, bytes) else str(self.local_device.local_key),
                }
                dev_data["caps"] = parse_device_capabilities(dev_data, self.overrides)
                dev_data["device_type"] = dev_data["caps"]["device_type"]
                dev_data["icon_url"] = dev_data["caps"]["icon_url"]
                self.devices = {dev_id: dev_data}
                return self.devices
            except Exception as err:
                raise UpdateFailed(f"Erreur de communication locale LAN avec {self.local_device.ip}: {err}") from err

        # --- 2. MOBILE EMULATION MODE (Smart Life, Thank's, Lidl...) ---
        if self.mobile_client:
            try:
                device_list = await self.mobile_client.get_devices()
                if not device_list and self.devices:
                    _LOGGER.warning(
                        "La découverte mobile a retourné 0 appareils pour %s alors que %d étaient actifs. Conservation des appareils existants.",
                        self.brand_name,
                        len(self.devices),
                    )
                    return self.devices

                devices_map: dict[str, dict[str, Any]] = {}
                raw_devices: list[dict[str, Any]] = []

                for dev in device_list:
                    dev_id = dev.get("id") or dev.get("devId") or dev.get("device_id")
                    if not dev_id:
                        continue

                    # Check for override IP and RTSP URL
                    dev_overrides = self.overrides.get(dev_id, {})
                    if dev_overrides.get("ip"):
                        dev["ip"] = dev_overrides["ip"]
                    if dev_overrides.get("rtsp_url"):
                        dev["rtsp_url"] = dev_overrides["rtsp_url"]

                    # Register or update local device if valid private LAN IP and local_key
                    local_key = dev.get("local_key")
                    ip = dev.get("ip")
                    proto_ver = str(dev.get("protocol_version") or "3.3")

                    if local_key and ip and is_private_lan_ip(ip):
                        current_local = self.local_devices.get(dev_id)
                        if current_local is None or current_local.ip != ip:
                            try:
                                self.local_devices[dev_id] = TuyaLocalDevice(
                                    device_id=dev_id,
                                    ip=ip,
                                    local_key=local_key,
                                    version=proto_ver,
                                )
                            except Exception as e:
                                _LOGGER.debug("Could not init local client for %s: %s", dev_id, e)

                    raw_devices.append(dev)

                # Parallel local polling for all active local devices
                local_results: dict[str, dict[str, Any]] = {}
                active_local_ids = [d["id"] for d in raw_devices if d.get("id") in self.local_devices]
                if active_local_ids:
                    tasks = [
                        self.local_devices[d_id].async_poll_status()
                        for d_id in active_local_ids
                    ]
                    poll_responses = await asyncio.gather(*tasks, return_exceptions=True)
                    for d_id, resp in zip(active_local_ids, poll_responses):
                        if isinstance(resp, dict) and resp:
                            local_results[d_id] = resp

                # Parallel mobile cloud status fetch ONLY for ONLINE devices missing DPs (never hammer offline devices)
                mobile_status_results: dict[str, dict[str, Any]] = {}
                missing_dp_ids = [
                    d["id"]
                    for d in raw_devices
                    if d.get("online", True) and d.get("id") not in local_results and not (d.get("dps") or {})
                ]
                if missing_dp_ids:
                    sem_mob = asyncio.Semaphore(8)

                    async def _fetch_mobile_status(d_id: str) -> dict[str, Any]:
                        async with sem_mob:
                            return await self.mobile_client.get_device_status(d_id)  # type: ignore[union-attr]

                    mob_responses = await asyncio.gather(
                        *[_fetch_mobile_status(d_id) for d_id in missing_dp_ids],
                        return_exceptions=True,
                    )
                    for d_id, resp in zip(missing_dp_ids, mob_responses):
                        if isinstance(resp, dict) and resp:
                            mobile_status_results[d_id] = resp

                for dev in raw_devices:
                    dev_id = dev["id"]
                    status_dict: dict[str, Any] = dict(dev.get("dps") or {})
                    polled_locally = False

                    if dev_id in local_results:
                        status_dict.update(local_results[dev_id])
                        polled_locally = True
                    elif dev_id in mobile_status_results:
                        status_dict.update(mobile_status_results[dev_id])

                    dev["dps_status"] = status_dict
                    dev["lan_active"] = polled_locally

                    # Resolve online state
                    if polled_locally:
                        dev["online"] = True
                    else:
                        dev["online"] = bool(dev.get("online", True))

                    # Capability and classification enrichment
                    caps = parse_device_capabilities(dev, self.overrides)
                    dev["caps"] = caps
                    dev["device_type"] = caps["device_type"]
                    dev["icon_url"] = caps["icon_url"]
                    dev["name"] = caps["name"]

                    devices_map[dev_id] = dev

                self.devices = devices_map
                self._maybe_reload_for_new_devices(devices_map)

                # Background LAN resolution & periodic OTA firmware scan (every 6h)
                if self.hass:
                    has_missing_ips = any(
                        not d.get("ip") or not is_private_lan_ip(d.get("ip"))
                        for d in devices_map.values()
                    )
                    if has_missing_ips:
                        self.hass.async_create_task(self.lan_resolver.async_resolve_missing_ips())
                    now_ts = time.monotonic()
                    if (self._last_ota_scan_ts == 0.0 or (now_ts - self._last_ota_scan_ts) > 21600.0) and hasattr(self.hass, "async_create_task"):
                        self._last_ota_scan_ts = now_ts
                        self.hass.async_create_task(self.async_check_ota())

                return devices_map
            except TuyaOEMAuthError as err:
                raise ConfigEntryAuthFailed(f"Authentification mobile expirée pour {self.brand_name}: {err}") from err
            except Exception as err:
                raise UpdateFailed(f"Erreur de communication mobile {self.brand_name}: {err}") from err

        # --- 3. DEVELOPER CLOUD MODE ---
        if self.client:
            try:
                device_list = await self.client.get_devices()
                devices_map: dict[str, dict[str, Any]] = {}
                valid_devs = [
                    (dev.get("id") or dev.get("devId") or dev.get("device_id"), dev)
                    for dev in device_list
                ]
                valid_devs = [(did, d) for did, d in valid_devs if did]

                sem = asyncio.Semaphore(8)

                async def _fetch_status(d_id: str) -> list[dict[str, Any]]:
                    async with sem:
                        return await self.client.get_device_status(d_id)  # type: ignore[union-attr]

                status_results = await asyncio.gather(
                    *[_fetch_status(d_id) for d_id, _ in valid_devs],
                    return_exceptions=True,
                )

                for (dev_id, dev), status_list in zip(valid_devs, status_results):
                    status_dict: dict[str, Any] = {}
                    # Pre-populate from inline status array returned by /v1.0/devices if available
                    inline_status = dev.get("status")
                    if isinstance(inline_status, list):
                        for item in inline_status:
                            if isinstance(item, dict) and "code" in item:
                                status_dict[item["code"]] = item.get("value")
                    if isinstance(status_list, list):
                        for item in status_list:
                            if isinstance(item, dict) and "code" in item:
                                status_dict[item["code"]] = item.get("value")

                    dev["dps_status"] = status_dict
                    dev["lan_active"] = False
                    dev["online"] = bool(dev.get("online", True))

                    caps = parse_device_capabilities(dev, self.overrides)
                    dev["caps"] = caps
                    dev["device_type"] = caps["device_type"]
                    dev["icon_url"] = caps["icon_url"]
                    dev["name"] = caps["name"]

                    devices_map[dev_id] = dev

                self.devices = devices_map
                self._maybe_reload_for_new_devices(devices_map)

                # Background LAN resolution & periodic OTA firmware scan (every 6h)
                if self.hass:
                    has_missing_ips = any(
                        not d.get("ip") or not is_private_lan_ip(d.get("ip"))
                        for d in devices_map.values()
                    )
                    if has_missing_ips:
                        self.hass.async_create_task(self.lan_resolver.async_resolve_missing_ips())
                    now_ts = time.monotonic()
                    if (self._last_ota_scan_ts == 0.0 or (now_ts - self._last_ota_scan_ts) > 21600.0) and hasattr(self.hass, "async_create_task"):
                        self._last_ota_scan_ts = now_ts
                        self.hass.async_create_task(self.async_check_ota())

                return devices_map
            except TuyaOEMAuthError as err:
                raise ConfigEntryAuthFailed(f"Authentification Cloud expirée pour {self.brand_name}: {err}") from err
            except TuyaOEMError as err:
                raise UpdateFailed(f"Erreur de communication avec le Cloud Tuya {self.brand_name}: {err}") from err

        return {}

    def async_schedule_delayed_refresh(self, delay_s: float = 3.5) -> None:
        """Schedule a follow-up cloud/LAN refresh (e.g. for BLE bridge locks like G30)."""
        if not self.hass or not hasattr(self.hass, "async_create_task"):
            return

        async def _delayed() -> None:
            await asyncio.sleep(delay_s)
            await self.async_request_refresh()

        self.hass.async_create_task(_delayed())

    def _apply_optimistic_dps(self, device_id: str, commands: list[dict[str, Any]]) -> None:
        """Immediately sync dps_status AND parsed_dps (caps) after a successful command."""
        if not self.data or device_id not in self.data:
            return
        dev = self.data[device_id]
        dps = dev.setdefault("dps_status", {})
        parsed = (dev.get("caps") or {}).get("parsed_dps") or {}
        def _dp_code(dp_obj: Any, fallback: str) -> str:
            if isinstance(dp_obj, dict):
                return str(dp_obj.get("code") or fallback).lower()
            return str(getattr(dp_obj, "code", None) or fallback).lower()

        is_lock_cmd = False
        for cmd in commands:
            c_key = str(cmd["code"])
            dps[c_key] = cmd["value"]
            if isinstance(dev.get("dps"), dict):
                dev["dps"][c_key] = cmd["value"]
            p_code = _dp_code(parsed.get(c_key), c_key)
            if p_code == "manual_lock" and cmd["value"] is True:
                is_lock_cmd = True
                # Optimistically reflect locked motor state until BLE bridge confirms
                for dp_id, info in parsed.items():
                    if _dp_code(info, str(dp_id)) == "lock_motor_state":
                        dps[str(dp_id)] = False
                        if isinstance(dev.get("dps"), dict):
                            dev["dps"][str(dp_id)] = False
        dev["caps"] = parse_device_capabilities(dev, self.overrides)
        self.async_set_updated_data(self.data)
        if is_lock_cmd:
            self.async_schedule_delayed_refresh(3.5)

    async def async_send_command(self, device_id: str, commands: list[dict[str, Any]]) -> bool:
        """Send command (prioritizing ultra-fast Local LAN, fallback to Cloud)."""
        # 1. Try local LAN execution if device is registered locally
        if device_id in self.local_devices:
            try:
                success = await self.local_devices[device_id].async_send_command(commands)
                if success:
                    self._apply_optimistic_dps(device_id, commands)
                    return True
            except Exception as err:
                _LOGGER.debug("Local command to %s failed (%s), trying cloud fallback", device_id, err)

        # 2. Try mobile client fallback
        if self.mobile_client:
            success = await self.mobile_client.send_command(device_id, commands)
            if success:
                self._apply_optimistic_dps(device_id, commands)
            return success

        # 3. Try developer cloud client fallback
        if self.client:
            success = await self.client.send_command(device_id, commands)
            if success:
                self._apply_optimistic_dps(device_id, commands)
            return success

        return False

    async def async_get_camera_stream(self, device_id: str) -> str | None:
        """Get live RTSP/HLS URL for a camera."""
        dev = (self.data or {}).get(device_id, {})
        overrides = self.overrides.get(device_id, {})

        # 1. User manual RTSP URL override
        custom_rtsp = overrides.get("rtsp_url") or dev.get("rtsp_url")
        if custom_rtsp and isinstance(custom_rtsp, str) and any(custom_rtsp.startswith(p) for p in ("rtsp://", "http://", "https://")):
            return custom_rtsp.strip()

        # 2. Check if a linked HA camera entity exists (from Tuya or DomoLink Camera)
        linked_cam = self.find_linked_camera_entity(device_id, dev.get("name", ""))
        if linked_cam and self.hass:
            try:
                from homeassistant.components.camera import async_request_stream
                stream_url = await async_request_stream(self.hass, linked_cam, fmt="hls")
                if stream_url:
                    return stream_url
            except Exception as e:
                _LOGGER.debug("Could not get stream from linked camera %s: %s", linked_cam, e)

        # 3. Mobile Client IPC endpoints
        if self.mobile_client:
            url = await self.mobile_client.get_camera_stream_url(device_id)
            if url:
                return url

        # 4. Developer Cloud endpoints
        if self.client:
            url = await self.client.get_camera_stream_url(device_id)
            if url:
                return url

        # Never generate fake RTSP URLs with raw local_keys that fail URL parsing and 404
        return None
