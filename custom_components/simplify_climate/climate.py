"""Simple dummy climate entity."""

from homeassistant.components.climate import ClimateEntity
from homeassistant.components.climate.const import ClimateEntityFeature

import logging
from collections import deque
from homeassistant.helpers.event import async_track_state_change_event, async_call_later
from homeassistant.util import dt as dt_util

from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.const import ATTR_TEMPERATURE, STATE_UNAVAILABLE, STATE_UNKNOWN
from datetime import datetime, timedelta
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
import asyncio
from homeassistant.helpers import entity_platform

from homeassistant.helpers import entity_registry as er

from .const import DEFAULT_HEATING_CHECK_ENABLED, DEFAULT_INITIAL_TEMPERATURE, DOMAIN

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up the Simplify Climate platform from config flow data."""
    data = config_entry.data
    name = data.get("name", "Simplify Climate")
    climate_entity = data.get("climate_entity")
    temperature_sensor_entity = data.get("temperature_sensor_entity")
    window_sensor_entity = data.get("window_sensor_entity")
    global_heating_entity = config_entry.options.get(
        "global_heating_entity", data.get("global_heating_entity")
    )
    initial_temperature = data.get("initial_temperature", DEFAULT_INITIAL_TEMPERATURE)
    heating_check_enabled = config_entry.options.get("heating_check_enabled", DEFAULT_HEATING_CHECK_ENABLED)

    # Tworzymy encję z parametrami
    climate = SimplifyClimate(
        name=name,
        climate_entity=climate_entity,
        temperature_sensor_entity=temperature_sensor_entity,
        window_sensor_entity=window_sensor_entity,
        global_heating_entity=global_heating_entity,
        initial_temperature=initial_temperature,
        heating_check_enabled=heating_check_enabled,
    )
    planned_climate = PlannedTemperatureClimate(climate, name)

    # Keep entity IDs compatible with the previous integration.
    # The configured physical thermostat is typically named <room>_urzadzenie.
    base_object_id = climate_entity.partition(".")[2]
    if base_object_id.endswith("_urzadzenie"):
        base_object_id = base_object_id[: -len("_urzadzenie")]

    entity_registry = er.async_get(hass)
    for entity, object_id in (
        (climate, base_object_id),
        (planned_climate, f"{base_object_id}_plan"),
    ):
        registered_entity_id = entity_registry.async_get_entity_id(
            "climate", DOMAIN, entity.unique_id
        )
        target_entity_id = f"climate.{object_id}"

        if registered_entity_id:
            if registered_entity_id != target_entity_id:
                entity_registry.async_update_entity(
                    registered_entity_id,
                    new_entity_id=target_entity_id,
                )
        else:
            entity_registry.async_get_or_create(
                "climate",
                DOMAIN,
                entity.unique_id,
                suggested_object_id=object_id,
                config_entry=config_entry,
            )

    async_add_entities([climate, planned_climate])

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "boost",     # nazwa serwisu -> climate.boost
        {},          # brak parametrów
        "async_boost"  # nazwa metody w klasie SimplifyClimate
    )

class SimplifyClimate(RestoreEntity, ClimateEntity):
    def __init__(
        self,
        name: str,
        climate_entity: str,
        temperature_sensor_entity: str,
        window_sensor_entity: str,
        global_heating_entity: str | None = None,
        initial_temperature: float = DEFAULT_INITIAL_TEMPERATURE,
        heating_check_enabled: bool = DEFAULT_HEATING_CHECK_ENABLED,
    ):
        self._name = f"{name} Temperatura zadana"
        # Zachowujemy dotychczasowy unique_id, aby nie zmienić entity_id
        # istniejącej encji przy aktualizacji integracji.
        self._unique_id = f"simplify_climate_{name.lower().replace(' ', '_')}"
        self._initial_temperature = float(initial_temperature)
        self._target_temperature = self._initial_temperature
        self._planned_temperature = self._initial_temperature
        self._current_temperature = None
        self._hvac_mode = "heat"
        self._hvac_modes = ["heat", "off"]
        self._hvac_action = "idle"
        self._external_temp_sensor = temperature_sensor_entity
        self._external_window_sensor = window_sensor_entity
        self._global_heating_entity = global_heating_entity
        self._unsub_global_heating = None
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
        self._heating_initial_trend_unsub = None
        self._heating_sample_unsub = None
        self._temperature_samples = deque()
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
            "global_heating_entity": self._global_heating_entity,
            "external_climate": self._external_climate,
            "histeresis": self._histeresis,
            "heating_started": self._heating_started,
            "error": self._error,
            "error_message": self._error_message,
            "heating_check_enabled": self._heating_check_enabled,
            "temperature_role": "target",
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
    def planned_temperature(self):
        return self._planned_temperature

    async def async_set_planned_temperature(self, temperature):
        """Apply a new plan value and always reapply it to the target."""
        temperature = float(temperature)
        target_changed = not isclose(
            temperature, self._target_temperature, abs_tol=0.001
        )
        self._planned_temperature = temperature
        if target_changed:
            self._clear_heating_error()
            self._target_temperature = temperature
        # An explicit plan application always re-evaluates the controller.
        self.validate_and_write_to_ha()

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

        # Ignore unchanged readings, but allow invalid/unavailable states to
        # clear a previously valid temperature.
        if old_val == new_val:
            return

        self._current_temperature = new_val
        if new_val is not None:
            self._record_temperature_sample(new_val)
            # If heating started without a valid sensor reading, begin the
            # initial trend window as soon as the first reading arrives.
            if (
                self._heating_check_enabled
                and self._hvac_action == "heating"
                and self._heating_check_id is not None
                and self._heating_check_initial_temperature is None
            ):
                self._heating_check_initial_temperature = new_val
                self._heating_check_last_trend = None
                self._temperature_samples.clear()
                self._record_temperature_sample(new_val)
                self._schedule_initial_trend_calculation(self._heating_check_id)

        self.validate_and_write_to_ha()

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
        if callable(self._unsub_global_heating):
            self._unsub_global_heating()
            self._unsub_global_heating = None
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
                if self._current_temperature is not None:
                    self._record_temperature_sample(self._current_temperature)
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

        # Globalne zapotrzebowanie może zmienić decyzję o zamknięciu zaworu.
        if self._global_heating_entity is not None:
            self._unsub_global_heating = async_track_state_change_event(
                self.hass,
                self._global_heating_entity,
                self._handle_global_heating_event,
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
        if callable(self._heating_initial_trend_unsub):
            self._heating_initial_trend_unsub()
        self._heating_initial_trend_unsub = None
        if callable(self._heating_sample_unsub):
            self._heating_sample_unsub()
        self._heating_sample_unsub = None
        self._temperature_samples.clear()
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
                lambda now: self.hass.add_job(self._async_check_heating, now, check_id),
            )

    async def _async_begin_heating_check(self, check_id):
        if (
            not self._heating_check_enabled
            or self._heating_error_active
            or self._hvac_action != "heating"
            or check_id != self._heating_check_id
        ):
            return

        self._heating_check_initial_temperature = self._current_temperature
        self._heating_check_last_trend = None
        self._temperature_samples.clear()
        if self._current_temperature is not None:
            self._record_temperature_sample(self._current_temperature)
            self._schedule_initial_trend_calculation(check_id)
        self._schedule_heating_check()
        self._schedule_heating_sample(check_id)

    def _schedule_heating_sample(self, check_id):
        """Collect periodic samples so the 10-minute trend has usable data."""
        if callable(self._heating_sample_unsub):
            self._heating_sample_unsub()
        self._heating_sample_unsub = None
        if (
            self._heating_check_enabled
            and self._hvac_action == "heating"
            and not self._heating_error_active
            and check_id == self._heating_check_id
        ):
            self._heating_sample_unsub = async_call_later(
                self.hass,
                60,
                lambda now: self.hass.add_job(self._async_record_heating_sample, now, check_id),
            )

    async def _async_record_heating_sample(self, now, check_id):
        self._heating_sample_unsub = None
        if (
            check_id != self._heating_check_id
            or not self._heating_check_enabled
            or self._heating_error_active
            or self._hvac_action != "heating"
        ):
            return
        if self._current_temperature is not None:
            self._record_temperature_sample(self._current_temperature)
        self._schedule_heating_sample(check_id)

    def _schedule_initial_trend_calculation(self, check_id):
        if callable(self._heating_initial_trend_unsub):
            self._heating_initial_trend_unsub()
        self._heating_initial_trend_unsub = async_call_later(
            self.hass,
            10 * 60,
            lambda now: self.hass.add_job(self._async_calculate_initial_trend, now, check_id),
        )

    async def _async_calculate_initial_trend(self, now, check_id):
        self._heating_initial_trend_unsub = None
        if (
            check_id != self._heating_check_id
            or not self._heating_check_enabled
            or self._heating_error_active
            or self._hvac_action != "heating"
        ):
            return

        if self._current_temperature is not None:
            self._record_temperature_sample(self._current_temperature)
        trend = self._calculate_temperature_trend(10)
        if trend is None:
            _LOGGER.debug(
                "Za mało danych do obliczenia początkowego trendu temperatury dla %s",
                self.entity_id,
            )
            return

        self._heating_check_last_trend = trend
        _LOGGER.debug(
            "Początkowy trend temperatury dla %s: %.4f °C/min",
            self.entity_id,
            trend,
        )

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
        if self._current_temperature is None:
            _LOGGER.debug(
                "Brak bieżącej temperatury podczas kontroli ogrzewania dla %s",
                self.entity_id,
            )
            self._schedule_heating_check()
            return

        # If heating began while the temperature sensor had no valid state,
        # establish the baseline at the first available reading.
        if self._heating_check_initial_temperature is None:
            self._heating_check_initial_temperature = self._current_temperature
            self._heating_check_last_trend = None
            self._temperature_samples.clear()
            self._record_temperature_sample(self._current_temperature)
            self._schedule_initial_trend_calculation(check_id)
            self._schedule_heating_check()
            return

        if self._current_temperature >= self._heating_check_initial_temperature + 0.1:
            self._heating_check_initial_temperature = None
            self._cancel_heating_check()
            self.synchronize_ha()
            return

        self._record_temperature_sample(self._current_temperature)
        trend = self._calculate_temperature_trend(10)
        if trend is None:
            _LOGGER.debug(
                "Brak wystarczających danych trendu do kontroli ogrzewania dla %s",
                self.entity_id,
            )
            self._schedule_heating_check()
            return

        # If the initial trend could not be collected, use the first valid
        # trend available at a scheduled check as the comparison baseline.
        if self._heating_check_last_trend is None:
            self._heating_check_last_trend = trend
            self._heating_check_initial_temperature = self._current_temperature
            _LOGGER.debug(
                "Ustalono zastępczy trend początkowy dla %s: %.4f °C/min",
                self.entity_id,
                trend,
            )
            self._schedule_heating_check()
            self.synchronize_ha()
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
        # End this diagnostic cycle without declaring a heating failure.
        self._cancel_heating_check()
        self.synchronize_ha()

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

    async def _handle_global_heating_event(self, event):
        """Re-evaluate the climate when global heating demand changes."""
        self.validate_and_write_to_ha()

    def validate_and_write_to_ha(self):
        try:

            # brak danych current_temperature -> nic nie robimy (idle)
            if self._current_temperature is None:
                self._cancel_heating_check()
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

    def _record_temperature_sample(self, temperature):
        """Keep recent temperature readings in this climate instance."""
        now = dt_util.utcnow()
        self._temperature_samples.append((now, float(temperature)))
        cutoff = now - timedelta(minutes=10)
        while self._temperature_samples and self._temperature_samples[0][0] < cutoff:
            self._temperature_samples.popleft()

    def _calculate_temperature_trend(self, minutes=10):
        """Calculate a simple first-to-last temperature trend in °C/min."""
        cutoff = dt_util.utcnow() - timedelta(minutes=minutes)
        samples = [sample for sample in self._temperature_samples if sample[0] >= cutoff]
        if len(samples) < 2:
            return None

        elapsed_minutes = (samples[-1][0] - samples[0][0]).total_seconds() / 60
        if elapsed_minutes <= 0:
            return None

        return (samples[-1][1] - samples[0][1]) / elapsed_minutes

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


class PlannedTemperatureClimate(RestoreEntity, ClimateEntity):
    """Expose the planned temperature while sharing the target climate controller."""

    def __init__(self, controller: SimplifyClimate, name: str):
        self._controller = controller
        self._attr_unique_id = f"{controller.unique_id}_planned_temperature"
        self._attr_name = f"{name} Temperatura według planu"
        self._unsub_controller = None

    @property
    def temperature_unit(self):
        return self._controller.temperature_unit

    @property
    def current_temperature(self):
        return self._controller.current_temperature

    @property
    def target_temperature(self):
        return self._controller.planned_temperature

    @property
    def hvac_mode(self):
        return self._controller.hvac_mode

    @property
    def hvac_modes(self):
        return self._controller.hvac_modes

    @property
    def hvac_action(self):
        return self._controller.hvac_action

    @property
    def supported_features(self):
        return ClimateEntityFeature.TARGET_TEMPERATURE

    @property
    def extra_state_attributes(self):
        attributes = dict(self._controller.extra_state_attributes)
        attributes["temperature_role"] = "planned"
        return attributes

    async def async_set_temperature(self, **kwargs):
        temperature = kwargs.get("temperature")
        if temperature is not None:
            await self._controller.async_set_planned_temperature(temperature)
            self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode):
        await self._controller.async_set_hvac_mode(hvac_mode)

    async def async_boost(self):
        await self._controller.async_boost()

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            restored_temperature = self._controller._parse_sensor_state(
                last_state.attributes.get("temperature")
            )
            if restored_temperature is not None:
                self._controller._planned_temperature = restored_temperature

        signal = self._controller._external_climate + "update_signal"
        self._unsub_controller = async_dispatcher_connect(
            self.hass, signal, self._handle_controller_update
        )
        self.async_write_ha_state()

    @callback
    def _handle_controller_update(self):
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self):
        if callable(self._unsub_controller):
            self._unsub_controller()
            self._unsub_controller = None
