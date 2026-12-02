"""Config flow for Simplify Climate."""

import math

from homeassistant import config_entries
import voluptuous as vol
from homeassistant.helpers.selector import selector

from .const import (
    DEFAULT_HEATING_CHECK_ENABLED,
    DEFAULT_INITIAL_TEMPERATURE,
    DEFAULT_LOG_LEVEL,
    DOMAIN,
)


class SimplifyClimateConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the configuration flow for Simplify Climate."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry):
        """Return the options flow for an existing entry."""
        return SimplifyClimateOptionsFlow()

    async def async_step_user(self, user_input=None):
        """Handle the initial setup step."""
        errors = {}

        if user_input is not None:
            entities = {
                "climate_entity": "climate",
                "temperature_sensor_entity": "sensor",
                "window_sensor_entity": "binary_sensor",
                "global_heating_entity": "binary_sensor",
                "heating_enabled_entity": "input_boolean",
            }

            for field, expected_domain in entities.items():
                entity_id = user_input.get(field)
                if not entity_id:
                    if field in ("window_sensor_entity", "heating_enabled_entity"):
                        continue
                    errors[field] = "entity_not_found"
                    continue

                actual_domain = entity_id.partition(".")[0]
                if actual_domain != expected_domain:
                    errors[field] = "invalid_entity_domain"
                elif self.hass.states.get(entity_id) is None:
                    errors[field] = "entity_not_found"

            try:
                initial_temperature = float(
                    user_input.get(
                        "initial_temperature", DEFAULT_INITIAL_TEMPERATURE
                    )
                )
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
                initial_temperature = DEFAULT_INITIAL_TEMPERATURE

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

        schema = vol.Schema(
            {
                vol.Required(
                    "name",
                    description={
                        "suggested_value": "Simplify Climate",
                    },
                ): str,
                vol.Required("climate_entity"): selector(
                    {"entity": {"domain": "climate"}}
                ),
                vol.Required("temperature_sensor_entity"): selector(
                    {"entity": {"domain": "sensor"}}
                ),
                vol.Optional("window_sensor_entity"): selector(
                    {"entity": {"domain": "binary_sensor"}}
                ),
                vol.Required("global_heating_entity"): selector(
                    {"entity": {"domain": "binary_sensor"}}
                ),
                vol.Optional("heating_enabled_entity"): selector(
                    {"entity": {"domain": "input_boolean"}}
                ),
                vol.Required(
                    "initial_temperature",
                    default=DEFAULT_INITIAL_TEMPERATURE,
                ): selector(
                    {
                        "number": {
                            "min": 5,
                            "max": 30,
                            "step": 0.5,
                            "unit_of_measurement": "°C",
                            "mode": "box",
                        }
                    }
                ),
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )


class SimplifyClimateOptionsFlow(config_entries.OptionsFlow):
    """Handle options for an existing Simplify Climate entry."""

    async def async_step_init(self, user_input=None):
        """Manage options for an existing config entry."""
        if user_input is not None:
            global_heating_entity = user_input.get("global_heating_entity")
            heating_enabled_entity = user_input.get("heating_enabled_entity") or None
            if heating_enabled_entity:
                if heating_enabled_entity.partition(".")[0] != "input_boolean":
                    return self.async_show_form(
                        step_id="init",
                        data_schema=self._get_options_schema(),
                        errors={"heating_enabled_entity": "invalid_entity_domain"},
                    )
                if self.hass.states.get(heating_enabled_entity) is None:
                    return self.async_show_form(
                        step_id="init",
                        data_schema=self._get_options_schema(),
                        errors={"heating_enabled_entity": "entity_not_found"},
                    )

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

            # Persist None explicitly when the optional selector is cleared,
            # so an old value in config_entry.data is not used as a fallback.
            user_input["heating_enabled_entity"] = heating_enabled_entity
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=self._get_options_schema(),
        )

    def _get_options_schema(self):
        """Build the options schema with defaults from the saved configuration."""
        current_global_heating_entity = self.config_entry.options.get(
            "global_heating_entity",
            self.config_entry.data.get("global_heating_entity"),
        )
        current_heating_enabled_entity = self.config_entry.options.get(
            "heating_enabled_entity",
            self.config_entry.data.get("heating_enabled_entity"),
        )

        schema = {
            vol.Optional(
                "heating_check_enabled",
                default=self.config_entry.options.get(
                    "heating_check_enabled", DEFAULT_HEATING_CHECK_ENABLED
                ),
            ): bool,
            vol.Optional(
                "global_heating_entity",
                default=current_global_heating_entity,
            ): selector({"entity": {"domain": "binary_sensor"}}),
            vol.Optional(
                "log_level",
                default=self.config_entry.options.get("log_level", DEFAULT_LOG_LEVEL),
            ): selector({
                "select": {
                    "options": [
                        {"value": "ERROR", "label": "ERROR"},
                        {"value": "WARNING", "label": "WARNING"},
                        {"value": "INFO", "label": "INFO"},
                        {"value": "DEBUG", "label": "DEBUG"},
                    ],
                    "mode": "dropdown",
                }
            }),
        }

        if current_heating_enabled_entity:
            schema[vol.Optional(
                "heating_enabled_entity",
                default=current_heating_enabled_entity,
            )] = selector({"entity": {"domain": "input_boolean"}})
        else:
            schema[vol.Optional("heating_enabled_entity")] = selector(
                {"entity": {"domain": "input_boolean"}}
            )

        return vol.Schema(schema)
