from homeassistant.components.climate import ClimateEntity
from homeassistant.components.climate.const import ClimateEntityFeature
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.const import ATTR_TEMPERATURE, STATE_UNAVAILABLE, STATE_UNKNOWN
from datetime import datetime, timedelta
import json
import numpy as np
import homeassistant.helpers.event as event
from homeassistant.components.sensor import (
    SensorEntity,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.core import callback
from math import isclose

async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up the Simplify Climate platform from config flow data."""
    data = config_entry.data
    name = data.get("name", "Simplify Climate")
    climate_entity = data.get("climate_entity")
    global_heating_entity = config_entry.options.get(
        "global_heating_entity", data.get("global_heating_entity")
    )
    heating_enabled_entity = config_entry.options.get(
        "heating_enabled_entity", data.get("heating_enabled_entity")
    )

    # Tworzymy encję z parametrami
    heating_entity = ClimateHeatingEntity(
        name=name,
        climate_entity=climate_entity,
        global_heating_entity=global_heating_entity,
        heating_enabled_entity=heating_enabled_entity,
        sensor_type="heating"
    )
    valve_open_entity = ClimateHeatingEntity(
        name=name,
        climate_entity=climate_entity,
        global_heating_entity=global_heating_entity,
        heating_enabled_entity=heating_enabled_entity,
        sensor_type="valve open"
    )
    eco_heating_entity = ClimateHeatingEntity(
        name=name,
        climate_entity=climate_entity,
        global_heating_entity=global_heating_entity,
        heating_enabled_entity=heating_enabled_entity,
        sensor_type="eco heating"
    )
    async_add_entities([heating_entity, valve_open_entity, eco_heating_entity])

class ClimateHeatingEntity(SensorEntity):
    def __init__(
        self,
        name: str,
        climate_entity: str,
        global_heating_entity: str | None,
        heating_enabled_entity: str | None,
        sensor_type: str,
    ):
        self._sensor_type = sensor_type.lower().replace(' ', '_')
        self._external_climate = climate_entity
        self._global_heating_entity = global_heating_entity
        self._heating_enabled_entity = heating_enabled_entity
        self._unsub_heating_enabled = None
        self._simplify_climate = None
        self._attr_name = name + " " + sensor_type
        self._attr_unique_id = f"simplify_climate_heating_{self._attr_name.lower().replace(' ', '_')}"
        self._attr_native_unit_of_measurement = "°C"
        self._attr_device_class = SensorDeviceClass.TEMPERATURE
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._info = ""
        self._value = None
        self._new_native_value = None
        self._unsub = None
        self._unsub_retry = None
        self._unsub_delayed_save = None
        self._is_added = False
        self.should_poll = False
        # self._attr_should_poll = False  # jeśli nie pollujesz
        # self._attr_force_update = True  # wymusza zapis w Recorderze nawet jeśli wartość się nie zmieni

    async def async_added_to_hass(self) -> None:
        """Subscribe to updates from the configured climate entity."""
        self._is_added = True
        signal = self._external_climate + "update_signal"
        self._unsub = async_dispatcher_connect(self.hass, signal, self._handle_update)
        if self._sensor_type == "heating" and self._heating_enabled_entity:
            self._unsub_heating_enabled = async_track_state_change_event(
                self.hass,
                [self._heating_enabled_entity],
                self._handle_heating_enabled_event,
            )
        self._simplify_climate = self._find_simplify_climate_entity()
        if self._simplify_climate is None:
            self._schedule_entity_discovery_retry()

    async def async_will_remove_from_hass(self) -> None:
        """Cancel subscriptions and pending callbacks before entity removal."""
        self._is_added = False
        for unsub_attr in (
            "_unsub",
            "_unsub_retry",
            "_unsub_delayed_save",
            "_unsub_heating_enabled",
        ):
            unsub = getattr(self, unsub_attr)
            if callable(unsub):
                unsub()
                setattr(self, unsub_attr, None)
        self._new_native_value = None

    @callback
    def _handle_heating_enabled_event(self, event):
        """Recalculate heating when the optional master switch changes."""
        self._handle_update()

    @callback
    def _handle_update(self):
        """Handle dispatcher updates synchronously while the entity is loaded."""
        if not self._is_added:
            return

        new_native_value = self._calc_native_value()
        if new_native_value is None and self._value is None:
            return
        if (
            new_native_value is not None
            and self._value is not None
            and isclose(self._value, new_native_value, abs_tol=0.01)
        ):
            return

        self._new_native_value = new_native_value
        self.async_write_ha_state()
        if callable(self._unsub_delayed_save):
            self._unsub_delayed_save()
        self._unsub_delayed_save = async_call_later(
            self.hass, 1, self._delayed_save
        )

    @callback
    def _delayed_save(self, now):
        """Apply the debounced value if the entity is still loaded."""
        self._unsub_delayed_save = None
        if not self._is_added:
            return
        self._value = self._new_native_value
        self._new_native_value = None
        self.async_write_ha_state()

    def _schedule_entity_discovery_retry(self):
        """Retry finding the target climate entity while this sensor is loaded."""
        if not self._is_added:
            return
        if callable(self._unsub_retry):
            self._unsub_retry()
        self._unsub_retry = async_call_later(
            self.hass, 5, self._retry_find_simplify_climate_entity
        )

    @callback
    def _retry_find_simplify_climate_entity(self, now):
        self._unsub_retry = None
        if not self._is_added:
            return
        self._simplify_climate = self._find_simplify_climate_entity()
        if self._simplify_climate is None:
            self._schedule_entity_discovery_retry()
        else:
            self._handle_update()

    @property
    def extra_state_attributes(self):
        return {
            "info": self._info,
            "external_climate": self._external_climate,
            "global_heating_entity": self._global_heating_entity,
        }

    def _heating_enabled(self):
        """Return the optional master heating switch state.

        None means the entity is not configured or is unavailable; in that
        case the sensor keeps its previous behavior for compatibility.
        """
        if not self._heating_enabled_entity:
            return None

        switch = self.hass.states.get(self._heating_enabled_entity)
        if switch is None or switch.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        if switch.state == "on":
            return True
        if switch.state == "off":
            return False
        return None

    def _main_heating(self):
        """Return the configured global heating-demand state."""
        if self._global_heating_entity is None:
            return None

        main_heating = self.hass.states.get(self._global_heating_entity)
        if main_heating is None:
            return None
        if main_heating.state == "on":
            return True
        if main_heating.state == "off":
            return False
        return None

    def _calc_native_value(self):
        try:
            climate = self.hass.states.get(self._simplify_climate)
            if climate is None:
                self._info = "nie znaleziono encji " + self._simplify_climate
                return None
            temp = climate.attributes.get("current_temperature")
            hvac = climate.attributes.get("hvac_action")

            valve_open = None
            try:
                v = climate.attributes.get("valve_open")
                if isinstance(v, str):
                    valve_open = v.strip().lower() == "true"
                else:
                    valve_open = bool(v)
            except:
                pass

            main_heating = None
            try:
                main_heating = self._main_heating();
            except:
                pass

            try:
                self._info = "T: "+str(temp)+", H: "+hvac+", v: "+str(valve_open) + ", mh: " + str(main_heating)
            except Exception as e:
                self._info = str(e)

            if self._sensor_type == "heating":
                if hvac != "heating":
                    return 0
                if self._heating_enabled() is False:
                    return 0
                return None if temp is None else round(float(temp), 2)
            elif self._sensor_type == "valve_open":
                if hvac == "heating" or valve_open is None:
                    return 0
                if valve_open and not main_heating:
                    return round(float(temp), 2)
                return 0
            elif self._sensor_type == "eco_heating":
                if hvac == "heating" or valve_open is None or main_heating is None:
                    return 0
                if valve_open and main_heating:
                    return round(float(temp), 2)
                return 0
            else:
                return 0
        except Exception as e:
            self._info = str(e)
            return 0

    @property
    def native_value(self) -> float | None:
        return self._value
        
    def _find_simplify_climate_entity(self):
        try:
            for entity in self.hass.states.async_entity_ids("climate"):
                state_obj = self.hass.states.get(entity)
                if (
                    state_obj
                    and state_obj.attributes.get("external_climate") == self._external_climate
                    and state_obj.attributes.get("temperature_role", "target") == "target"
                ):
                    return entity
        except:
            pass
        return None

