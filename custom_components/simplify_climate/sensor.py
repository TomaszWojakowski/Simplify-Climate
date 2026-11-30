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
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
)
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

    # Tworzymy encję z parametrami
    heating_entity = ClimateHeatingEntity(
        name=name,
        climate_entity=climate_entity,
        global_heating_entity=global_heating_entity,
        sensor_type="heating"
    )
    valve_open_entity = ClimateHeatingEntity(
        name=name,
        climate_entity=climate_entity,
        global_heating_entity=global_heating_entity,
        sensor_type="valve open"
    )
    eco_heating_entity = ClimateHeatingEntity(
        name=name,
        climate_entity=climate_entity,
        global_heating_entity=global_heating_entity,
        sensor_type="eco heating"
    )
    async_add_entities([heating_entity, valve_open_entity, eco_heating_entity])

class ClimateHeatingEntity(SensorEntity):
    def __init__(
        self,
        name: str,
        climate_entity: str,
        global_heating_entity: str | None,
        sensor_type: str,
    ):
        self._sensor_type = sensor_type.lower().replace(' ', '_')
        self._external_climate = climate_entity
        self._global_heating_entity = global_heating_entity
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
        self.should_poll = False
        # self._attr_should_poll = False  # jeśli nie pollujesz
        # self._attr_force_update = True  # wymusza zapis w Recorderze nawet jeśli wartość się nie zmieni

    async def async_added_to_hass(self) -> None:
        """Subskrybuj sygnał od klimatu — climate powinien wysyłać async_dispatcher_send przy aktualizacji."""
        # sygnał unikatowy dla danego klimatu
        signal = self._external_climate + "update_signal"
        self._unsub = async_dispatcher_connect(self.hass, signal, self._handle_update)

        self._simplify_climate = self._find_simplify_climate_entity()
        # jeśli nie znaleziono, ustaw retry co np. 5 sekund
        if not self._simplify_climate:
            self.hass.loop.call_later(5, self._retry_find_simplify_climate_entity)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    @callback
    async def _handle_update(self):
        new_native_value = self._calc_native_value()
        try:
            if new_native_value is None and self._value is None:
                return
            if new_native_value is not None and self._value is not None and isclose(self._value, new_native_value, abs_tol=0.01):
                return
        except Exception as e:
            self._info = str(e)
            self._value = new_native_value
            self.async_write_ha_state()
        self.async_write_ha_state()
        self._new_native_value = new_native_value
        self.hass.loop.call_later(1, self.delayed_save)

    def delayed_save(self):
        self._value = self._new_native_value
        self._new_native_value = None
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self):
        return {
            "info": self._info,
            "external_climate": self._external_climate,
            "global_heating_entity": self._global_heating_entity,
        }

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

    def _retry_find_other_entity(self):
        self._simplify_climate = self._find_simplify_climate_entity()
        if not self._simplify_climate:
            # jeśli nadal nie znaleziono, możesz spróbować ponownie
            self.hass.loop.call_later(5, self._retry_find_other_entity)
