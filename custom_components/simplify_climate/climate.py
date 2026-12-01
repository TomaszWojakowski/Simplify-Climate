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
        self._aqara_expected = None
        self._aqara_generation = 0
        self._aqara_task = None
        self._monitor_timer_unsub = None
        self._monitor_mode = None
        self._monitor_stage = None
        self._monitor_previous_temperature = None
        self._monitor_previous_time = None
        self._monitor_initial_trend = None
        self._monitor_restart_count = 0
        self._monitor_read_retries = 0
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
            self._target_temperature = temperature
        # An explicit plan application always re-evaluates the controller.
        self.validate_and_write_to_ha()

    @property
    def hvac_mode(self):
        return self._hvac_mode
    
    async def async_set_hvac_mode(self, hvac_mode):
        if hvac_mode is not None and hvac_mode in self._hvac_modes:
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
        # A latched error is intentionally cleared on HA startup and integration reload.
        self._error = False
        self._error_message = ""
        self._heating_error_active = False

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
        # Clear the latched error before evaluating whether heating can start.
        self._clear_heating_error()
        self._hvac_mode = "heat"
        if self._hvac_action == "heating":
            self.synchronize_ha()
            return
        if self._current_temperature is None or self._current_temperature > self._target_temperature:
            self.validate_and_write_to_ha()
            return
        self.heat_start()
        self.synchronize_ha()

    def _cancel_heating_check(self):
        """Cancel diagnostic timers and invalidate pending Aqara operations."""
        for attr in ("_heating_check_unsub", "_heating_initial_trend_unsub",
                     "_heating_sample_unsub", "_monitor_timer_unsub"):
            unsub = getattr(self, attr, None)
            if callable(unsub):
                unsub()
            setattr(self, attr, None)
        self._temperature_samples.clear()
        self._heating_check_generation += 1
        self._heating_check_id = None
        self._aqara_generation += 1
        task = self._aqara_task
        self._aqara_task = None
        if task is not None and not task.done():
            task.cancel()
        self._monitor_mode = None
        self._monitor_stage = None
        self._monitor_previous_temperature = None
        self._monitor_previous_time = None
        self._monitor_initial_trend = None
        self._monitor_read_retries = 0

    def _clear_heating_error(self):
        """Clear a latched error only after explicit Boost or integration setup."""
        self._error = False
        self._error_message = ""
        self._heating_error_active = False
        self._cancel_heating_check()
        if self._hvac_action == "off" and self._hvac_mode == "heat":
            self._hvac_action = "idle"

    def _start_aqara_operation(self, target: float, monitor_mode: str | None):
        """Start Mechanism A; Mechanism B follows only after confirmation."""
        self._cancel_heating_check()
        self._aqara_expected = float(target)
        if not self._heating_check_enabled:
            self.external_climate_set_temperature(target)
            return
        generation = self._aqara_generation
        self._monitor_mode = monitor_mode
        self._monitor_restart_count = 0
        self._aqara_task = self.hass.async_create_task(
            self._async_verify_aqara(target, generation, monitor_mode)
        )

    async def _async_send_aqara(self, target: float):
        await self.hass.services.async_call(
            "climate", "set_temperature",
            {"entity_id": self._external_climate, "temperature": float(target)},
        )

    def _aqara_matches(self, target: float) -> bool:
        state = self.hass.states.get(self._external_climate)
        if state is None or state.state != "heat":
            return False
        actual = self._parse_sensor_state(state.attributes.get("temperature"))
        return actual is not None and abs(actual - target) <= 1.0

    async def _async_wait_aqara_report(self, target: float, generation: int) -> bool:
        deadline = dt_util.utcnow() + timedelta(seconds=5)
        while dt_util.utcnow() < deadline:
            if generation != self._aqara_generation:
                return False
            if self._aqara_matches(target):
                return True
            await asyncio.sleep(0.25)
        return generation == self._aqara_generation and self._aqara_matches(target)

    async def _async_verify_aqara(self, target: float, generation: int,
                                  monitor_mode: str | None):
        """Mechanism A: first send plus five retries, one minute apart."""
        try:
            for attempt in range(6):
                if generation != self._aqara_generation or self._heating_error_active:
                    return
                await self._async_send_aqara(target)
                if await self._async_wait_aqara_report(target, generation):
                    if generation == self._aqara_generation and monitor_mode:
                        self._start_thermal_monitor(monitor_mode, generation)
                    return
                if attempt < 5:
                    await asyncio.sleep(55)
            if generation == self._aqara_generation:
                await self._async_fail_monitor("Aqara nie przyjęła oczekiwanej wartości zadanej")
                try:
                    await self._async_send_aqara(5.0)
                except Exception:
                    _LOGGER.exception("Nie udało się wysłać bezpiecznej wartości 5°C do Aqary")
        except asyncio.CancelledError:
            raise
        except Exception:
            _LOGGER.exception("Błąd komunikacji z Aqarą dla %s", self.entity_id)
            if generation == self._aqara_generation:
                await self._async_fail_monitor("Błąd komunikacji z termostatem Aqara")
                try:
                    await self._async_send_aqara(5.0)
                except Exception:
                    _LOGGER.exception("Nie udało się wysłać bezpiecznej wartości 5°C do Aqary")

    def _start_thermal_monitor(self, mode: str, generation: int):
        if generation != self._aqara_generation or self._heating_error_active:
            return
        self._monitor_mode = mode
        self._monitor_stage = "zero"
        self._monitor_previous_temperature = None
        self._monitor_previous_time = None
        self._monitor_initial_trend = None
        self._monitor_read_retries = 0
        self._monitor_started_at = dt_util.utcnow()
        self._schedule_monitor_check(0, self._async_monitor_zero, generation)

    def _schedule_monitor_check(self, delay: int, method, generation: int):
        if callable(self._monitor_timer_unsub):
            self._monitor_timer_unsub()
        self._monitor_timer_unsub = async_call_later(
            self.hass, delay,
            lambda now: self.hass.async_create_task(method(generation)),
        )

    async def _async_monitor_temperature(self, generation: int, retry_method):
        if generation != self._aqara_generation or self._heating_error_active:
            return None
        value = self._current_temperature
        if value is not None:
            self._monitor_read_retries = 0
            return float(value)
        if self._monitor_read_retries < 2:
            self._monitor_read_retries += 1
            self._schedule_monitor_check(60, retry_method, generation)
            return None
        await self._async_fail_monitor("Brak odczytu temperatury po dwóch ponowieniach")
        return None

    async def _async_monitor_zero(self, generation: int):
        self._monitor_timer_unsub = None
        value = await self._async_monitor_temperature(generation, self._async_monitor_zero)
        if value is None:
            return
        self._monitor_previous_temperature = value
        self._monitor_previous_time = dt_util.utcnow()
        self._monitor_stage = "ten"
        self._schedule_monitor_check(600, self._async_monitor_ten, generation)

    def _monitor_trend(self, value: float):
        if self._monitor_previous_temperature is None or self._monitor_previous_time is None:
            return None
        elapsed = (dt_util.utcnow() - self._monitor_previous_time).total_seconds()
        if elapsed <= 0:
            return None
        return round((value - self._monitor_previous_temperature) * 1800 / elapsed, 5)

    async def _async_monitor_ten(self, generation: int):
        self._monitor_timer_unsub = None
        value = await self._async_monitor_temperature(generation, self._async_monitor_ten)
        if value is None:
            return
        self._monitor_initial_trend = self._monitor_trend(value)
        self._monitor_previous_temperature = value
        self._monitor_previous_time = dt_util.utcnow()
        self._monitor_stage = "thirty"
        self._schedule_monitor_check(1200, self._async_monitor_thirty, generation)

    async def _async_monitor_thirty(self, generation: int):
        self._monitor_timer_unsub = None
        value = await self._async_monitor_temperature(generation, self._async_monitor_thirty)
        if value is None:
            return
        trend = self._monitor_trend(value)
        initial = self._monitor_initial_trend
        if trend is None or initial is None:
            await self._async_fail_monitor("Nie można obliczyć trendu temperatury")
            return
        self._monitor_previous_temperature = value
        self._monitor_previous_time = dt_util.utcnow()
        if self._monitor_mode == "cooling":
            if trend > 0.3:
                await self._async_fail_monitor("Temperatura nie spada po wyłączeniu grzania")
            elif trend < initial:
                self._finish_thermal_monitor()
            else:
                await self._recover_aqara(generation, no_error_after_limit=True)
            return
        if trend > initial and trend >= 0.3:
            self._finish_thermal_monitor()
            return
        self._monitor_stage = "sixty"
        self._schedule_monitor_check(1800, self._async_monitor_heating_later, generation)

    async def _async_monitor_heating_later(self, generation: int):
        self._monitor_timer_unsub = None
        value = await self._async_monitor_temperature(generation, self._async_monitor_heating_later)
        if value is None:
            return
        trend = self._monitor_trend(value)
        if trend is None:
            await self._async_fail_monitor("Nie można obliczyć trendu temperatury")
            return
        self._monitor_previous_temperature = value
        self._monitor_previous_time = dt_util.utcnow()
        elapsed = (dt_util.utcnow() - self._monitor_started_at).total_seconds() / 60
        threshold = 0.15 if elapsed < 75 else 0.3
        if trend < threshold:
            await self._recover_aqara(generation)
            return
        self._monitor_stage = "later"
        self._schedule_monitor_check(1800, self._async_monitor_heating_later, generation)

    def _finish_thermal_monitor(self):
        if callable(self._monitor_timer_unsub):
            self._monitor_timer_unsub()
        self._monitor_timer_unsub = None
        self._monitor_mode = None
        self._monitor_stage = None
        self._monitor_previous_temperature = None
        self._monitor_previous_time = None
        self._monitor_initial_trend = None
        self._monitor_read_retries = 0

    async def _recover_aqara(self, generation: int, no_error_after_limit: bool = False):
        if generation != self._aqara_generation or self._heating_error_active:
            return
        if self._monitor_restart_count >= 1:
            if no_error_after_limit:
                self._finish_thermal_monitor()
            else:
                await self._async_fail_monitor("Brak oczekiwanej reakcji termicznej po resecie Aqary")
            return
        self._monitor_restart_count += 1
        try:
            opposite = 5.0 if self._aqara_expected == 30.0 else 30.0
            await self._async_send_aqara(opposite)
            await asyncio.sleep(7)
            if generation != self._aqara_generation or self._heating_error_active:
                return
            target = 30.0 if self._hvac_action == "heating" and self._hvac_mode == "heat" else 5.0
            self._aqara_expected = target
            await self._async_send_aqara(target)
            if not await self._async_wait_aqara_report(target, generation):
                await self._async_fail_monitor("Aqara nie potwierdziła wartości po sekwencji resetującej")
                return
            self._start_thermal_monitor("heating" if target == 30.0 else "cooling", generation)
        except asyncio.CancelledError:
            raise
        except Exception:
            _LOGGER.exception("Sekwencja resetująca Aqary nie powiodła się dla %s", self.entity_id)
            await self._async_fail_monitor("Nie udało się wykonać sekwencji resetującej Aqarę")

    async def _async_fail_monitor(self, message: str):
        self._error = True
        self._error_message = message
        self._heating_error_active = True
        self._hvac_mode = "off"
        self._hvac_action = "off"
        self._valve_open = False
        self._heating_started = None
        self._finish_thermal_monitor()
        self._aqara_generation += 1
        task = self._aqara_task
        self._aqara_task = None
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()
        self.synchronize_ha()

    def heat_off(self):
        was_heating = self._hvac_action == "heating"
        self._hvac_action = "off"
        self._heating_started = None
        self._valve_open = False
        if not self._heating_error_active and (was_heating or self._aqara_expected != 5.0):
            self._start_aqara_operation(5.0, "cooling" if was_heating else None)

    def heat_stop(self):
        was_heating = self._hvac_action == "heating"
        self._hvac_action = "idle"
        self._heating_started = None
        self._valve_open = False
        if not self._heating_error_active and (was_heating or self._aqara_expected != 5.0):
            self._start_aqara_operation(5.0, "cooling" if was_heating else None)

    def heat_start(self):
        if self._heating_error_active:
            return
        if self._hvac_action == "heating" and self._aqara_expected == 30.0:
            return
        self._hvac_action = "heating"
        self._heating_started = dt_util.utcnow()
        self._valve_open = True
        self._start_aqara_operation(30.0, "heating")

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
                # The active monitor owns bounded retries for missing readings.
                if self._monitor_mode is None:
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
                    self.heat_stop()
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
        """Fallback watchdog; it never competes with an active A/B operation."""
        if not self._heating_check_enabled or self._heating_error_active:
            return
        if self._aqara_task is not None and not self._aqara_task.done():
            return
        if self._monitor_mode is not None:
            return
        expected = 30.0 if self._hvac_action == "heating" else 5.0
        if not self._aqara_matches(expected):
            self._start_aqara_operation(expected, "heating" if expected == 30.0 else None)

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
