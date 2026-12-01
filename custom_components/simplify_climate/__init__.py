"""Simplify Climate integration - init file."""

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from .climate import SimplifyClimate
from .const import DOMAIN


async def async_setup(hass: HomeAssistant, config: dict):
    """Register integration-specific entity services."""
    from homeassistant.helpers.service import async_register_platform_entity_service

    async_register_platform_entity_service(
        hass,
        service_domain=DOMAIN,
        service_name="boost",
        entity_domain="climate",
        func="async_boost",
        schema={},
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Set up a Simplify Climate config entry."""
    await hass.config_entries.async_forward_entry_setups(
        entry, ["climate", "sensor", "binary_sensor"]
    )
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Simplify Climate config entry."""
    return await hass.config_entries.async_unload_platforms(
        entry, ["climate", "sensor", "binary_sensor"]
    )


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the integration when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)
