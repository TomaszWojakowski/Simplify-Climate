"""Config flow for Simplify Climate."""

import math

from homeassistant import config_entries
import voluptuous as vol
from homeassistant.helpers.selector import selector

from .const import DOMAIN


class SimplifyClimateConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Simplify Climate."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry):
        return SimplifyClimateOptionsFlow(config_entry)

    async def async_step_user(self, user_input=None):
        """Initial step for config flow."""
        errors = {}

        if user_input is not None:
            # Check entity IDs, their domains and whether they currently exist.
            entities = {
                "climate_entity": "climate",
                "temperature_sensor_entity": "sensor",
                "window_sensor_entity": "binary_sensor",
                "global_heating_entity": "binary_sensor",
            }

            for field, expected_domain in entities.items():
                entity_id = user_input.get(field)
                if not entity_id:
                    if field == "window_sensor_entity":
                        continue
                    errors[field] = "entity_not_found"
                    continue

                actual_domain = entity_id.partition(".")[0]
                if actual_domain != expected_domain:
                    errors[field] = "invalid_entity_domain"
                elif self.hass.states.get(entity_id) is None:
                    errors[field] = "entity_not_found"

            # Accept only finite temperatures from 5 to 30°C in 0.5°C steps.
            try:
                initial_temperature = float(user_input.get("initial_temperature", 20.0))
                valid_temperature = (
                    math.isfinite(initial_temperature)
                    and 5 <= initial_temperature <= 30
                    and math.isclose(
                        (initial_temperature - 5) * 2,
                        round((initial_temperature - 5) * 2),
                        abs_tol=1e-8,
                    )
                )
            except (TypeError, ValueError):
                valid_temperature = False
                initial_temperature = 20.0

            if not valid_temperature:
                errors["initial_temperature"] = "invalid_initial_temperature"

            if not errors:
                climate_entity = user_input["climate_entity"]

                # Also detect entries created before this unique ID was introduced.
                if any(
                    entry.data.get("climate_entity") == climate_entity
                    for entry in self._async_current_entries()
                ):
                    return self.async_abort(reason="already_configured")

                await self.async_set_unique_id(climate_entity)
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=user_input["name"],
                    data={
                        **user_input,
                        "initial_temperature": initial_temperature,
                    },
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
                "global_heating_entity",
                description={"name": "Encja globalnego zapotrzebowania na ciepło"}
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

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )



class SimplifyClimateOptionsFlow(config_entries.OptionsFlow):
    """Options flow for an existing Simplify Climate entry."""

    def __init__(self, config_entry):
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            global_heating_entity = user_input.get("global_heating_entity")
            if global_heating_entity:
                if global_heating_entity.partition(".")[0] != "binary_sensor":
                    return self.async_show_form(
                        step_id="init",
                        data_schema=self._get_options_schema(),
                        errors={"global_heating_entity": "invalid_entity_domain"},
                    )
                if self.hass.states.get(global_heating_entity) is None:
                    return self.async_show_form(
                        step_id="init",
                        data_schema=self._get_options_schema(),
                        errors={"global_heating_entity": "entity_not_found"},
                    )
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=self._get_options_schema(),
        )

    def _get_options_schema(self):
        """Build options schema, also allowing existing entries to set the source."""
        current_global_heating_entity = self.config_entry.options.get(
            "global_heating_entity",
            self.config_entry.data.get("global_heating_entity"),
        )
        return vol.Schema({
            vol.Optional(
                "heating_check_enabled",
                default=self.config_entry.options.get("heating_check_enabled", True),
            ): bool,
            vol.Optional(
                "global_heating_entity",
                default=current_global_heating_entity,
            ): selector({"entity": {"domain": "binary_sensor"}}),
        })
