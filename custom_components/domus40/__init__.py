"""The EFAPEL Domus40 integration."""

from __future__ import annotations

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import Domus40Client, sanitize_host
from .const import DEFAULT_PORT, DOMAIN, HUB_MODEL, MANUFACTURER, PLATFORMS
from .coordinator import Domus40Coordinator

type Domus40ConfigEntry = ConfigEntry[Domus40Coordinator]


async def async_setup_entry(hass: HomeAssistant, entry: Domus40ConfigEntry) -> bool:
    """Set up EFAPEL Domus40 from a config entry."""
    host = sanitize_host(entry.data[CONF_HOST])
    port = int(entry.data.get(CONF_PORT, DEFAULT_PORT))
    username = entry.data[CONF_USERNAME]
    password = entry.data[CONF_PASSWORD]

    # Use a dedicated session with DummyCookieJar so JSESSIONID is managed cleanly per client.
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())
    client = Domus40Client(
        session=session,
        host=host,
        port=port,
        username=username,
        password=password,
    )

    coordinator = Domus40Coordinator(
        hass=hass,
        entry=entry,
        client=client,
        host=host,
        port=port,
    )
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    device_registry = dr.async_get(hass)
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, coordinator.hub_identifier)},
        manufacturer=MANUFACTURER,
        model=HUB_MODEL,
        name=f"Domus40 Home Server ({host})",
        configuration_url=f"http://{host}:{port}/domotics",
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    return True


async def async_unload_entry(hass: HomeAssistant, entry: Domus40ConfigEntry) -> bool:
    """Unload a Domus40 config entry."""
    coordinator: Domus40Coordinator = entry.runtime_data
    await coordinator.async_shutdown_tasks()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(
    hass: HomeAssistant, entry: Domus40ConfigEntry
) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
