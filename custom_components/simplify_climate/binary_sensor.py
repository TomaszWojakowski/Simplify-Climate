"""Binary sensors for Simplify Climate."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up the heating error binary sensor."""
    data = config_entry.data
    async_add_entities(
        [
            SimplifyClimateHeatingError(
                name=data.get("name", "Simplify Climate"),
                external_climate=data.get("climate_entity"),
            )
        ]
    )


class SimplifyClimateHeatingError(BinarySensorEntity):
    """Expose the heating diagnostic error of one Simplify Climate instance."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_should_poll = False

    def __init__(self, name: str, external_climate: str):
        self._name = name
        self._external_climate = external_climate
        self._attr_name = f"{name} Heating error"
        climate_key = external_climate.lower().replace(".", "_")
        self._attr_unique_id = f"simplify_climate_heating_error_{climate_key}"
        self._is_on = False
        self._error_message = ""
        self._simplify_climate_entity = None

    @property
    def is_on(self) -> bool:
        return self._is_on

    @property
    def extra_state_attributes(self):
        return {
            "error_message": self._error_message,
            "simplify_climate_entity": self._simplify_climate_entity,
        }

    async def async_added_to_hass(self) -> None:
        """Subscribe to updates from the corresponding climate entity."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._external_climate + "update_signal",
                self._handle_climate_update,
            )
        )
        self._refresh_from_climate()
        self.async_write_ha_state()

    @callback
    def _handle_climate_update(self) -> None:
        self._refresh_from_climate()
        self.async_write_ha_state()

    def _refresh_from_climate(self) -> None:
        """Read diagnostic attributes from the matching Simplify Climate entity."""
        self._simplify_climate_entity = None
        self._is_on = False
        self._error_message = ""

        for entity_id in self.hass.states.async_entity_ids("climate"):
            state = self.hass.states.get(entity_id)
            if (
                state is None
                or state.attributes.get("external_climate") != self._external_climate
                or state.attributes.get("temperature_role", "target") != "target"
            ):
                continue

            self._simplify_climate_entity = entity_id
            self._is_on = state.attributes.get("error", False) is True
            self._error_message = state.attributes.get("error_message", "") or ""
            return
