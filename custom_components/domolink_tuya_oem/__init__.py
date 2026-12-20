"""The DomoLink Tuya OEM Multi-Brand Integration."""
from __future__ import annotations

import logging
import os

from homeassistant.components import frontend
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import register_websocket_handlers
from .const import (
    CONF_BRAND,
    CONF_CLIENT_ID,
    CONF_COUNTRY_CODE,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_ENDPOINT,
    CONF_IP_ADDRESS,
    CONF_LOCAL_KEY,
    CONF_MODE,
    CONF_PASSWORD,
    CONF_PROTOCOL_VERSION,
    CONF_SCHEMA,
    CONF_SECRET,
    CONF_SHOW_SIDEBAR_PANEL,
    CONF_USERNAME,
    DEFAULT_COUNTRY_CODE,
    DEFAULT_SHOW_SIDEBAR_PANEL,
    DOMAIN,
    MODE_LOCAL,
    MODE_MOBILE,
    OEM_PROFILES,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL,
    PLATFORMS,
    VERSION,
)
from .coordinator import TuyaOEMDataCoordinator
from .tuya_api import (
    TuyaOEMAuthError,
    TuyaOEMClient,
    TuyaOEMError,
    TuyaOEMMobileClient,
)
from .tuya_local import TuyaLocalDevice

_LOGGER = logging.getLogger(__name__)


async def _async_register_static_path(hass: HomeAssistant) -> None:
    """Register static path for DomoLink Tuya frontend."""
    if hass.data.get(DOMAIN, {}).get("static_registered"):
        return
    frontend_dir = os.path.join(os.path.dirname(__file__), "frontend")
    if hasattr(hass.http, "async_register_static_paths"):
        from homeassistant.components.http import StaticPathConfig
        await hass.http.async_register_static_paths([
            StaticPathConfig("/domolink_tuya_panel", frontend_dir, False)
        ])
    else:
        hass.http.register_static_path(
            "/domolink_tuya_panel",
            frontend_dir,
            cache_headers=False,
        )
    hass.data.setdefault(DOMAIN, {})["static_registered"] = True


@callback
def async_sync_sidebar_panel(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Register or remove custom DomoLink glassmorphism panel in HA sidebar."""
    entries = hass.config_entries.async_entries(DOMAIN)
    if entries:
        show_panel = any(
            bool(
                e.options.get(
                    CONF_SHOW_SIDEBAR_PANEL,
                    e.data.get(CONF_SHOW_SIDEBAR_PANEL, DEFAULT_SHOW_SIDEBAR_PANEL),
                )
            )
            for e in entries
        )
    else:
        show_panel = bool(
            entry.options.get(
                CONF_SHOW_SIDEBAR_PANEL,
                entry.data.get(CONF_SHOW_SIDEBAR_PANEL, DEFAULT_SHOW_SIDEBAR_PANEL),
            )
        )
    try:
        panels = hass.data.get("frontend_panels")
        if isinstance(panels, dict) and PANEL_URL in panels:
            frontend.async_remove_panel(hass, PANEL_URL)
        elif not show_panel:
            frontend.async_remove_panel(hass, PANEL_URL)
    except Exception:
        pass

    if not show_panel:
        hass.data.setdefault(DOMAIN, {})["panel_registered"] = False
        return

    try:
        frontend.async_register_built_in_panel(
            hass,
            component_name="custom",
            sidebar_title=PANEL_TITLE,
            sidebar_icon=PANEL_ICON,
            frontend_url_path=PANEL_URL,
            config={
                "_panel_custom": {
                    "name": "domolink-tuya-panel",
                    "module_url": f"/domolink_tuya_panel/domolink-tuya-panel.js?v={VERSION}",
                }
            },
            require_admin=False,
            update=True,
        )
        hass.data.setdefault(DOMAIN, {})["panel_registered"] = True
    except (ValueError, Exception) as e:
        _LOGGER.debug("Panel registration notice: %s", e)


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Sync sidebar panel when entry options change."""
    async_sync_sidebar_panel(hass, entry)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up DomoLink Tuya OEM from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    # Register WebSocket handlers once
    if not hass.data[DOMAIN].get("ws_registered"):
        register_websocket_handlers(hass)
        hass.data[DOMAIN]["ws_registered"] = True

    # Register frontend static path & sync sidebar panel
    await _async_register_static_path(hass)
    async_sync_sidebar_panel(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    data = entry.data
    mode = data.get(CONF_MODE, MODE_LOCAL)
    brand_key = data.get(CONF_BRAND, "thanks")
    profile = OEM_PROFILES.get(brand_key, {})
    brand_name = profile.get("name", brand_key.upper())

    # --- 1. MOBILE SMARTPHONE EMULATION SETUP ---
    if mode == MODE_MOBILE:
        username = data[CONF_USERNAME]
        password = data[CONF_PASSWORD]
        country_code = data.get(CONF_COUNTRY_CODE, DEFAULT_COUNTRY_CODE)

        session = async_get_clientsession(hass)
        cache_bucket = hass.data.setdefault(DOMAIN, {}).setdefault("mobile_clients_cache", {})
        cache_key = f"{brand_key}_{username.strip().lower()}"
        cached_client = cache_bucket.get(cache_key)
        if (
            cached_client is not None
            and getattr(cached_client, "password", None) == password
            and getattr(cached_client, "country_code", None) == str(country_code).strip()
            and getattr(cached_client, "session_data", None) is not None
            and getattr(cached_client, "_client", None) is not None
        ):
            mobile_client = cached_client
            mobile_client._session = session
            _LOGGER.debug("Réutilisation de la session mobile en cache pour %s (%s)", brand_name, username)
        else:
            mobile_client = TuyaOEMMobileClient(
                brand_key=brand_key,
                username=username,
                password=password,
                country_code=country_code,
                session=session,
            )
            cache_bucket[cache_key] = mobile_client

        coordinator = TuyaOEMDataCoordinator(
            hass,
            brand_name=brand_name,
            mobile_client=mobile_client,
            entry_id=entry.entry_id,
        )

        try:
            await coordinator.async_config_entry_first_refresh()
        except TuyaOEMAuthError as err:
            _LOGGER.error("Erreur d'authentification mobile pour %s (%s): %s", brand_name, username, err)
            return False
        except TuyaOEMError as err:
            _LOGGER.warning("Impossible de joindre la passerelle mobile Tuya pour %s (%s): %s", brand_name, username, err)
            raise ConfigEntryNotReady from err

        hass.data[DOMAIN][entry.entry_id] = {
            "coordinator": coordinator,
            "mobile_client": mobile_client,
            "brand_name": brand_name,
            "mode": MODE_MOBILE,
        }

        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        return True

    # --- 2. LOCAL LAN SETUP ---
    if mode == MODE_LOCAL:
        dev_id = data[CONF_DEVICE_ID]
        ip = data[CONF_IP_ADDRESS]
        local_key = data[CONF_LOCAL_KEY]
        version = data.get(CONF_PROTOCOL_VERSION, "3.3")
        dev_name = data.get(CONF_DEVICE_NAME, f"{brand_name} ({ip})")

        local_device = TuyaLocalDevice(
            device_id=dev_id,
            ip=ip,
            local_key=local_key,
            version=version,
        )

        coordinator = TuyaOEMDataCoordinator(
            hass,
            brand_name=brand_name,
            local_device=local_device,
            device_meta={"name": dev_name, "product_name": f"{brand_name} Local"},
            entry_id=entry.entry_id,
        )

        await coordinator.async_config_entry_first_refresh()

        hass.data[DOMAIN][entry.entry_id] = {
            "coordinator": coordinator,
            "brand_name": brand_name,
            "mode": MODE_LOCAL,
        }

        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        return True

    # --- 3. DEVELOPER CLOUD SETUP ---
    client_id = data[CONF_CLIENT_ID]
    secret = data[CONF_SECRET]
    endpoint = data.get(CONF_ENDPOINT, "https://openapi.tuyaeu.com")
    schema = data.get(CONF_SCHEMA, profile.get("schema", "thanksapp"))

    session = async_get_clientsession(hass)
    client = TuyaOEMClient(
        endpoint=endpoint,
        client_id=client_id,
        secret=secret,
        schema=schema,
        session=session,
    )

    coordinator = TuyaOEMDataCoordinator(
        hass,
        brand_name=brand_name,
        client=client,
        entry_id=entry.entry_id,
    )

    try:
        await coordinator.async_config_entry_first_refresh()
    except TuyaOEMAuthError as err:
        _LOGGER.error("Erreur d'authentification pour %s (%s): %s", brand_name, client_id, err)
        return False
    except TuyaOEMError as err:
        _LOGGER.warning("Impossible de joindre le Cloud Tuya pour %s (%s): %s", brand_name, client_id, err)
        raise ConfigEntryNotReady from err

    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        "client": client,
        "brand_name": brand_name,
        "mode": "cloud",
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entry_data = hass.data[DOMAIN].pop(entry.entry_id, None)
        if entry_data:
            if "coordinator" in entry_data and entry_data["coordinator"]:
                await entry_data["coordinator"].async_stop_local_discovery()
            if "client" in entry_data and entry_data["client"]:
                await entry_data["client"].close()
            if "mobile_client" in entry_data and entry_data["mobile_client"]:
                await entry_data["mobile_client"].close()

        # If no active entries remain, remove panel
        active_entries = [
            k for k, v in hass.data[DOMAIN].items()
            if isinstance(v, dict) and "coordinator" in v
        ]
        if not active_entries:
            try:
                frontend.async_remove_panel(hass, PANEL_URL)
                hass.data[DOMAIN]["panel_registered"] = False
            except Exception:
                pass

    return unload_ok
