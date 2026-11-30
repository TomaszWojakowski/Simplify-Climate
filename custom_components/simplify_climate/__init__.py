"""Simplify Climate integration - init file."""

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from .climate import SimplifyClimate
from .const import DOMAIN

async def async_setup(hass: HomeAssistant, config: dict):
    """Nothing to do here, entities are added via config flow."""
    return True

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Nothing to do here, entities are added via config flow."""
    # Przekazujemy config entry do platformy 'climate'
    await hass.config_entries.async_forward_entry_setups(entry, ["climate", "sensor"])
    return True
