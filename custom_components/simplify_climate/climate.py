"""Simple dummy climate entity."""

from homeassistant.components.climate import ClimateEntity
from homeassistant.components.climate.const import ClimateEntityFeature

import logging
from homeassistant.helpers.event import async_track_state_change_event, async_call_later
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.util import dt as dt_util

from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.const import ATTR_TEMPERATURE, STATE_UNAVAILABLE, STATE_UNKNOWN
from datetime import datetime, timedelta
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
from math import isclose
import asyncio
from homeassistant.helpers import entity_platform

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up the Simplify Climate platform from config flow data."""
    data = config_entry.data
    name = data.get("name", "Simplify Climate")
    climate_entity = data.get("climate_entity")
    temperature_sensor_entity = data.get("temperature_sensor_entity")
    window_sensor_entity = data.get("window_sensor_entity")
    initial_temperature = data.get("initial_temperature", 20.0)
    heating_check_enabled = config_entry.options.get("heating_check_enabled", True)

    # Tworzymy encję z parametrami
    climate = SimplifyClimate(
        name=name,
        climate_entity=climate_entity,
        temperature_sensor_entity=temperature_sensor_entity,
        window_sensor_entity=window_sensor_entity,
        initial_temperature=initial_temperature,
        heating_check_enabled=heating_check_enabled,
    )
    async_add_entities([climate])

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "boost",     # nazwa serwisu -> climate.boost
        {},          # brak parametrów
        "async_boost"  # nazwa metody w klasie SimplifyClimate
    )

class SimplifyClimate(RestoreEntity, ClimateEntity):
    def __init__(self, name: str, climate_entity: str, temperature_sensor_entity: str, window_sensor_entity: str, initial_temperature: float = 20.0, heating_check_enabled: bool = True):
        self._name = name
        self._unique_id = f"simplify_climate_{self._name.lower().replace(' ', '_')}"
        self._initial_temperature = float(initial_temperature)
        self._target_temperature = self._initial_temperature
        self._current_temperature = None
        self._hvac_mode = "heat"
        self._hvac_modes = ["heat", "off"]
        self._hvac_action = "idle"
        self._external_temp_sensor = temperature_sensor_entity
        self._external_window_sensor = window_sensor_entity
        self._unsub_external_temp_sensor = None
        self._external_climate = climate_entity
        self._valve_open = None
        self._unsub_external_window_sensor = None
        self._window_open = False
        self._histeresis = float(0.5)
        self._heating_started = None
        self._error = False
        self._error_message = ""
        self._heating_check_enabled = heating_check_enabled
        self._heating_check_initial_temperature = None
        self._heating_check_last_trend = 0.0
        self._heating_check_unsub = None
        self._heating_check_id = None
        self._heating_check_generation = 0
        self._heating_error_active = False
        self._unsub_check_climate = None
        self._started = False
        self._lock = asyncio.Lock()
        self._last_external_climate_set_temperature = datetime.now()

    @property
    def extra_state_attributes(self):
        return {
            "window_open": self._window_open,
            "valve_open": self._valve_open,
            "external_temperature_sensor": self._external_temp_sensor,
            "external_window_sensor": self._external_window_sensor,
            "external_climate": self._external_climate,
            "histeresis": self._histeresis,
            "heating_started": self._heating_started,
            "error": self._error,
            "error_message": self._error_message,
            "heating_check_enabled": self._heating_check_enabled,
        }

    @property
    def unique_id(self) -> str:
        return self._unique_id

    @property
    def hvac_action(self):
        return self._hvac_action

    @property
    def name(self):
        return self._name

    @property
    def window_open(self):
        return self._window_open

    @property
    def temperature_unit(self):
        return "°C"

    @property
    def current_temperature(self):
        return self._current_temperature

    @property
    def target_temperature(self):
        return self._target_temperature

    @property
    def hvac_mode(self):
        return self._hvac_mode
    
    async def async_set_hvac_mode(self, hvac_mode):
        if hvac_mode is not None and hvac_mode in self._hvac_modes:
            if hvac_mode == "heat" and self._hvac_mode != "heat":
                self._clear_heating_error()
            self._hvac_mode = hvac_mode
            self.validate_and_write_to_ha()

    @property
    def hvac_modes(self):
        return self._hvac_modes

    @property
    def supported_features(self):
        return ClimateEntityFeature.TARGET_TEMPERATURE

    async def async_set_temperature(self, **kwargs):
        temperature = kwargs.get("temperature")
        if temperature is not None and not isclose(float(temperature), float(self._target_temperature), abs_tol=0.001):
            self._clear_heating_error()
            self._target_temperature = float(temperature)
            self.validate_and_write_to_ha()

    async def _external_temp_sensor_changed(self, entity_id, old_state, new_state):
        # ignoruj brak stanu
        if new_state is None:
            if (self._current_temperature is None):
                return
            self._current_temperature = None
            self.validate_and_write_to_ha()
            return

        #w praktyce warto sprawdzić czy nastąpiła zmiana wartości
        old_val = None
        if old_state is not None:
            old_val = self._parse_sensor_state(old_state.state)

        new_val = self._parse_sensor_state(new_state.state)
        # brak nowej wartości
        if not new_val:
            return

        # jeśli nie zmieniło się nic sensownego, nie robić update
        if old_val == new_val:
            return

        # zapisz wartość lokalnie i zaktualizuj stan encji climate
        self._current_temperature = new_val

        # odśwież HA (zwróć uwagę: nie blokuje)
        self.validate_and_write_to_ha()
        # self._started = True

    async def _external_window_sensor_changed(self, entity_id, old_state, new_state):
        # brak stanu
        if new_state is None:
            if self._window_open is False:
                return
            self._window_open = False
            self.validate_and_write_to_ha()
            return

        #w praktyce warto sprawdzić czy nastąpiła zmiana wartości
        old_val = None
        if old_state is not None:
            old_val = old_state.state

        new_val = new_state.state

        # jeśli nie zmieniło się nic sensownego, nie robić update
        if old_val == new_val:
            return

        # zapisz wartość lokalnie i zaktualizuj stan encji climate
        self._window_open = (new_val == "on")

        # odśwież HA (zwróć uwagę: nie blokuje)
        self.validate_and_write_to_ha()


    def _parse_sensor_state(self, raw_state):
        """Spróbuj sparsować wartość sensora jako float. Obsłuż brak/unknown/unavailable."""
        if raw_state in (None, STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        try:
            value = float(raw_state)
            return value
        except (ValueError, TypeError):
            _LOGGER.debug("Nie można sparsować stanu sensora '%s' jako float", raw_state)
            return None

    async def async_will_remove_from_hass(self):
        """Wywoływane przy usuwaniu encji — odsubskrybuj listener."""
        if callable(self._unsub_external_temp_sensor):
            try:
                self._unsub_external_temp_sensor()
            except Exception as err:
                _LOGGER.exception("Błąd przy odsubskrybowaniu listenera czujnika temperature=y: %s", err)
            finally:
                self._unsub_external_temp_sensor = None
        if callable(self._unsub_external_window_sensor):
            try:
                self._unsub_external_window_sensor()
            except Exception as err:
                _LOGGER.exception("Błąd przy odsubskrybowaniu listenera czujnika okna: %s", err)
            finally:
                self._unsub_external_window_sensor = None
        self._cancel_heating_check()
        if callable(self._unsub_check_climate):
            self._unsub_check_climate()
            self._unsub_check_climate = None


    async def async_added_to_hass(self):
        # wywołaj super() by RestoreEntity zarejestrował się poprawnie
        await super().async_added_to_hass()
        # Przywróć poprzednią temperaturę zadaną; initial_temperature działa tylko przy pierwszym uruchomieniu.
        last_state = await self.async_get_last_state()
        if last_state is not None:
            restored_temperature = self._parse_sensor_state(last_state.attributes.get("temperature"))
            if restored_temperature is not None:
                self._target_temperature = restored_temperature
            if self._heating_check_enabled:
                self._error = last_state.attributes.get("error", False) is True
                self._error_message = last_state.attributes.get("error_message", "") or ""
                self._heating_error_active = self._error
                if self._heating_error_active:
                    self._hvac_mode = "off"

        # sensor temperatury
        if (self._external_temp_sensor is not None):
            temp_state = self.hass.states.get(self._external_temp_sensor)
            if temp_state:
                self._current_temperature = self._parse_sensor_state(temp_state.state)
            self._unsub_external_temp_sensor = async_track_state_change_event(
                self.hass,
                self._external_temp_sensor,
                self._handle_external_temp_sensor_event
            )
        # sensor okna
        if (self._external_window_sensor is not None):
            window_state = self.hass.states.get(self._external_window_sensor)
            if window_state:
                self._window_open = window_state.state != "off"
            else:
                self._window_open = False
            self._unsub_external_window_sensor = async_track_state_change_event(
                self.hass,
                self._external_window_sensor,
                self._handle_external_window_sensor_event
            )

        # wymuś odświeżenie encji w HA (pokaże atrybuty)
        self.validate_and_write_to_ha()

        self._unsub_check_climate = event.async_track_time_interval(
            self.hass, self.check_climate, timedelta(seconds=5)
        )

    def external_climate_set_temperature(self, new_temp):
        self.hass.async_create_task(
            self.async_external_climate_set_temperature(new_temp)
        )

    async def async_external_climate_set_temperature(self, new_temp):
        #działąmy synchronicznie, żeby dwa wątki czasem nie ustawiły temperatury w tym samym czasie
        async with self._lock:
            # jeśli ustawiane mniej niż 5 sekund temu to nie ustawiamy i tak ustawi ją check_climate
            if datetime.now() - self._last_external_climate_set_temperature < timedelta(seconds=10):
                return

            # sprawdź bieżącą temperaturę a jesli się nie da to przerywamy
            # i tak jest zabezpieczenie check_climate, które jak będzie dostępny termostat to ją ustawi
            temp = 0
            try:
                climate_state = self.hass.states.get(self._external_climate)
                if climate_state is None:
                    return
                if climate_state.state not in ["heat"]:
                    return
                temp = float(climate_state.attributes.get("temperature"))
            except:
                pass

            # jeśli ustawiana temperatura jest praktycznie taka sama jak już ustawiona to nie ustawiamy
            if isclose(new_temp, temp, abs_tol=0.01):
                return

            # właściwe ustawienie temperatury
            self.hass.async_create_task(
                self.hass.services.async_call(
                    domain="climate",
                    service="set_temperature",
                    service_data={
                        "entity_id": self._external_climate, 
                        "temperature": new_temp
                    }
                )
            )
            self._last_external_climate_set_temperature = datetime.now()

    async def async_boost(self):
        if self._hvac_action == "heating":
            return
        if self._current_temperature is None or self._current_temperature > self._target_temperature:
            return
        self._clear_heating_error()
        self.heat_start()
        self.synchronize_ha()

    def _cancel_heating_check(self):
        if callable(self._heating_check_unsub):
            self._heating_check_unsub()
        self._heating_check_unsub = None
        self._heating_check_generation += 1
        self._heating_check_id = None

    def _schedule_heating_check(self):
        if callable(self._heating_check_unsub):
            self._heating_check_unsub()
        self._heating_check_unsub = None
        if (
            self._heating_check_enabled
            and self._hvac_action == "heating"
            and not self._heating_error_active
            and self._heating_check_id is not None
        ):
            check_id = self._heating_check_id
            self._heating_check_unsub = async_call_later(
                self.hass,
                30 * 60,
                lambda now: self.hass.async_create_task(
                    self._async_check_heating(now, check_id)
                ),
            )

    async def _async_begin_heating_check(self, check_id):
        if (
            not self._heating_check_enabled
            or self._heating_error_active
            or self._current_temperature is None
            or check_id != self._heating_check_id
        ):
            return
        initial_temperature = self._current_temperature
        try:
            initial_trend = await self.calculate_trend_from(self._external_temp_sensor, 10)
        except Exception:
            initial_trend = 0.0
            _LOGGER.exception("Nie udało się odczytać początkowego trendu temperatury dla %s", self.entity_id)
        if check_id != self._heating_check_id or self._hvac_action != "heating":
            return
        self._heating_check_initial_temperature = initial_temperature
        self._heating_check_last_trend = initial_trend
        self._schedule_heating_check()

    def _clear_heating_error(self):
        self._error = False
        self._error_message = ""
        self._heating_error_active = False
        self._heating_check_initial_temperature = None
        self._cancel_heating_check()
        if self._hvac_action == "off" and self._hvac_mode == "heat":
            self._hvac_action = "idle"

    async def _async_check_heating(self, now, check_id):
        if check_id != self._heating_check_id:
            return
        self._heating_check_unsub = None
        if not self._heating_check_enabled or self._heating_error_active or self._hvac_action != "heating":
            return
        if self._current_temperature is None or self._heating_check_initial_temperature is None:
            return

        if self._current_temperature > self._heating_check_initial_temperature + 0.1:
            self._heating_check_initial_temperature = None
            self.synchronize_ha()
            return

        try:
            trend = await self.calculate_trend_from(self._external_temp_sensor, 10)
        except Exception:
            _LOGGER.exception("Nie udało się obliczyć trendu temperatury dla %s", self.entity_id)
            self._schedule_heating_check()
            return

        if trend > 0 or trend > self._heating_check_last_trend:
            # Start another 30-minute stage from the current temperature,
            # matching the original Node-RED flow.
            self._heating_check_initial_temperature = self._current_temperature
            self._heating_check_last_trend = trend
            self._schedule_heating_check()
            self.synchronize_ha()
            return

        if trend < 0 and trend <= self._heating_check_last_trend:
            self._error = True
            self._error_message = "Termostat nie grzeje"
            self._heating_error_active = True
            self._heating_check_initial_temperature = None
            self._hvac_mode = "off"
            self.heat_off()
            self.synchronize_ha()
            return

        # A flat trend without improvement matches neither Node-RED branch.
        # End this check without declaring a heating failure.

    def heat_off(self):
        self._cancel_heating_check()
        self._hvac_action = "off"
        self._heating_started = None
        self.external_climate_set_temperature(5)
        self._valve_open = False

    def heat_stop(self):
        self._cancel_heating_check()
        self._heating_check_initial_temperature = None
        self._hvac_action = "idle"
        self._heating_started = None
        self.external_climate_set_temperature(5)
        self._valve_open = False

    def heat_start(self):
        if self._heating_error_active:
            return
        self._hvac_action = "heating"
        self._heating_started = datetime.now()
        self.external_climate_set_temperature(30)
        self._valve_open = True
        if self._heating_check_enabled:
            self._heating_check_id = self._heating_check_generation
            self.hass.async_create_task(
                self._async_begin_heating_check(self._heating_check_id)
            )

    def _main_heating(self):
        try:
            main_heating = self.hass.states.get("binary_sensor.potrzeba_grzania")
            if main_heating:
                if main_heating.state == "off":
                    return False
                else:
                    return True
        except:
            pass
        return None

    def validate_and_write_to_ha(self):
        try:

            # brak danych current_temperature -> nic nie robimy (idle)
            if self._current_temperature is None:
                self._hvac_action = "idle"
                return

            # jeśli tryb jest wyłączony, nie grzej
            if self._hvac_mode != "heat":
                self.heat_off()
                return

            if self._heating_error_active:
                self.heat_off()
                return

            # za ciepło, zamykamy zawór
            if (self._current_temperature >= self._target_temperature + self._histeresis):
                # jeśli  główny zawór nadal grzeje to wyłączamy i zamykamy zawór
                mf = self._main_heating()
                if mf is None or mf:
                    self.heat_stop()
                    return

            # otwarte okno
            if (self._window_open):
                self.heat_stop()
                return

            # rozpoczynamy grzenia
            if (self._hvac_action in ["idle", "off"]):
                if (self._current_temperature < self._target_temperature - self._histeresis):
                    self.heat_start()
                    return

            # kończymy grzać
            if (self._hvac_action == "heating"):
                if (self._current_temperature >= self._target_temperature):
                    self._hvac_action = "idle"
                    return

            # jeśli tryb grzania a akcja off to korygujemy na idle
            if (self._hvac_mode == "heat" and self._hvac_action == "off"):
                self._hvac_action = "idle"

            # jeśli nie ustawialiśmy jeszcze zaworu to ustawiamy na podstawie wyznaczonego stanu 
            if self._valve_open is None:
                if (self._hvac_action == "heating"):
                    self.heat_start()
                else:
                    if (self._hvac_mode == "heat"):
                        self.heat_stop()
                    else:
                        self.heat_off()

        except Exception as err:
            self._hvac_action = "idle"

        finally:
            # odśwież HA
            self.synchronize_ha()

    def synchronize_ha(self):
        self.async_write_ha_state()
        async_dispatcher_send(self.hass, self._external_climate+ "update_signal")

    async def calculate_trend_from(self, entity, minutes):
        states = await self.get_temperature_history(entity, minutes)
        if len(states) < 2:
            return 0

        # Przygotowanie danych do regresji liniowej
        # times = czas w minutach od pierwszego pomiaru
        times = np.array([(t[1] - states[0][1]).total_seconds() / 60 for t in states])
        temps = np.array([t[0] for t in states])

        # macierz do regresji liniowej y = slope * x + intercept
        A = np.vstack([times, np.ones(len(times))]).T

        # least squares fit
        slope, _ = np.linalg.lstsq(A, temps, rcond=None)[0]

        # slope = trend w °C / min
        return slope

    async def get_temperature_history(self, entity, minutes):
        """Read temperature history directly from the Home Assistant Recorder."""
        end_time = dt_util.utcnow()
        start_time = end_time - timedelta(minutes=minutes)
        recorder = get_instance(self.hass)
        states_by_entity = await recorder.async_add_executor_job(
            get_significant_states,
            self.hass,
            start_time,
            end_time,
            [entity],
            None,
            True,
            False,
            False,
            True,
            False,
        )

        history = []
        for state in states_by_entity.get(entity, []):
            try:
                temperature = float(state.state)
                timestamp = state.last_changed
                if timestamp is not None:
                    history.append((temperature, timestamp))
            except (AttributeError, TypeError, ValueError):
                continue
        return history

    async def check_climate(self, now):
        climate_state = self.hass.states.get(self._external_climate)
        if climate_state is None:
            return
        if climate_state.state not in ["heat"]:
            return
        temp = float(climate_state.attributes.get("temperature"))
        if (self._hvac_action == "heating" and temp < 29):
            self.external_climate_set_temperature(30)
        elif (self._hvac_action != "heating" and not self._valve_open and temp > 6):
            self.external_climate_set_temperature(5)

    async def _handle_external_temp_sensor_event(self, event):
        await self._external_temp_sensor_changed(
            event.data["entity_id"],
            event.data.get("old_state"),
            event.data.get("new_state"),
        )

    async def _handle_external_window_sensor_event(self, event):
        await self._external_window_sensor_changed(
            event.data["entity_id"],
            event.data.get("old_state"),
            event.data.get("new_state"),
        )
