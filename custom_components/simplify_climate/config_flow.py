"""Config flow for Simplify Climate."""
from homeassistant import config_entries
import voluptuous as vol
from homeassistant.helpers.selector import selector
from .const import DOMAIN


class SimplifyClimateConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Simplify Climate."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Initial step for config flow."""
        if user_input is not None:
            user_input["initial_temperature"] = float(
                user_input.get("initial_temperature", 20.0)
            )

            return self.async_create_entry(
                title=user_input["name"],
                data=user_input
            )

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
            vol.Required(
                "initial_temperature",
                default=20.0,
                description={"name": "Temperatura początkowa"}
            ): selector({
                "number": {
                    "min": 5,
                    "max": 30,
                    "step": 0.5,
                    "unit_of_measurement": "°C",
                    "mode": "box"
                }
            }),
        })

        return self.async_show_form(step_id="user", data_schema=schema)
