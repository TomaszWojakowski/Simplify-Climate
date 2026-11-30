"""Config flow for Simplify Climate."""
from homeassistant import config_entries
import voluptuous as vol
from homeassistant.helpers.selector import selector
from homeassistant.const import CONF_ENTITY_ID
from .const import DOMAIN

class SimplifyClimateConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Simplify Climate."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Initial step for config flow."""
        if user_input is not None:
            # Konwersja initial_temperature na float, zamiana przecinka na kropkę
            temp_input = user_input.get("initial_temperature", "20")
            try:
                temp_float = float(str(temp_input).replace(",", "."))
            except (ValueError, TypeError):
                temp_float = 20.0
            user_input["initial_temperature"] = temp_float

            # Tworzymy entry w HA
            return self.async_create_entry(
                title=user_input["name"],
                data=user_input
            )

        # Tworzymy formularz z labelkami i selectorami
        schema = vol.Schema({
            vol.Required(
                "name",
                description={"name": "Nazwa urządzenia", "suggested_value": "Simplify Climate"}
            ): str,
            vol.Required(
                "climate_entity",
                description={"name": "Encja termostatu"}
            ): selector({"entity": {"domain": "climate"}}),
            vol.Required(
                "temperature_sensor_entity",
                description={"name": "Sensor temperatury"}
            ): selector({"entity": {"domain": "sensor"}}),            
            vol.Optional(
                "window_sensor_entity",
                description={"name": "Sensor otwarcia okna"}
            ): selector({"entity": {"domain": "binary_sensor"}}),
        })

        return self.async_show_form(step_id="user", data_schema=schema)
