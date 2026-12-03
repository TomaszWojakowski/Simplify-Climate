"""Simple dummy climate entity."""

from homeassistant.components.climate import ClimateEntity
from homeassistant.components.climate.const import ClimateEntityFeature

import logging
from homeassistant.helpers.event import async_track_state_change_event, async_call_later
from homeassistant.util import dt as dt_util

from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.const import ATTR_TEMPERATURE, STATE_UNAVAILABLE, STATE_UNKNOWN
from datetime import timedelta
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

from .const import (
    AQARA_COMMAND_ATTEMPTS,
    AQARA_COMMAND_INTERVAL_SECONDS,
    AQARA_MAX_RECOVERY_RESTARTS,
    AQARA_RECOVERY_PULSE_SECONDS,
    AQARA_STATE_TIMEOUT_SECONDS,
    AQARA_TARGET_TOLERANCE,
    DEFAULT_EXPECTED_TREND,
    DEFAULT_HEATING_CHECK_ENABLED,
    DEFAULT_INITIAL_TEMPERATURE,
    DEFAULT_LOG_LEVEL,
    LOG_LEVELS,
    DOMAIN,
    TEMPERATURE_READ_RETRIES,
    INITIALIZATION_RETRIES,
    INITIALIZATION_RETRY_INTERVAL_SECONDS,
)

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
    log_level = config_entry.options.get("log_level", DEFAULT_LOG_LEVEL)
    entry_logger = logging.getLogger(f"{__name__}.{config_entry.entry_id}")
    entry_logger.setLevel(LOG_LEVELS.get(log_level, LOG_LEVELS[DEFAULT_LOG_LEVEL]))
    entry_logger.info("Uruchamianie wpisu Simplify Climate; poziom logowania: %s", log_level)

    # Tworzymy encję z parametrami
    climate = SimplifyClimate(
        name=name,
        climate_entity=climate_entity,
        temperature_sensor_entity=temperature_sensor_entity,
        window_sensor_entity=window_sensor_entity,
        global_heating_entity=global_heating_entity,
        initial_temperature=initial_temperature,
        heating_check_enabled=heating_check_enabled,
        logger=entry_logger,
    )
    planned_climate = PlannedTemperatureClimate(climate, name)

    # Keep entity IDs compatible with the previous integration.
    # The configured physical thermostat is typically named <room>_urzadzenie.
    base_object_id = climate_entity.partition(".")[2]
    if base_object_id.endswith("_urzadzenie"):
        base_object_id = base_object_id[: -len("_urzadzenie")]

    # Pomijamy techniczny człon "_virtual" w nazwach encji źródłowych.
    # Dotyczy to zarówno encji temperatury zadanej, jak i encji planowanej.
    base_object_id = "_".join(
        part for part in base_object_id.split("_") if part != "virtual"
    )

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
                target_entry = entity_registry.async_get(target_entity_id)
                if target_entry is None or target_entry.unique_id == entity.unique_id:
                    entity_registry.async_update_entity(
                        registered_entity_id,
                        new_entity_id=target_entity_id,
                    )
                else:
                    entry_logger.warning(
                        "Nie można zmienić entity_id %s na %s dla unique_id=%s, "
                        "ponieważ ten identyfikator jest już zajęty przez unique_id=%s. "
                        "Pozostawiam dotychczasowy entity_id %s.",
                        registered_entity_id,
                        target_entity_id,
                        entity.unique_id,
                        target_entry.unique_id,
                        registered_entity_id,
                    )
        else:
            target_entry = entity_registry.async_get(target_entity_id)
            if target_entry is not None and target_entry.unique_id != entity.unique_id:
                entry_logger.warning(
                    "Docelowy entity_id %s jest już zajęty przez unique_id=%s. "
                    "Rejestruję encję z automatycznie dobranym identyfikatorem.",
                    target_entity_id,
                    target_entry.unique_id,
                )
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
        logger=None,
    ):
        self._logger = logger or _LOGGER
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
        self._external_temperature_select = None
        self._external_temperature_number = None
        self._external_temperature_initialized = False
        self._external_temperature_lock = asyncio.Lock()
        self._external_discovery_unsub = None
        self._external_discovery_minute_retries = 0
        self._external_discovery_hourly_retries = 0
        self._initialization_unsub = None
        self._initialization_retries = 0
        self._external_climate = climate_entity
        self._valve_open = None
        self._unsub_external_window_sensor = None
        self._window_open = False
        self._histeresis = float(0.5)
        self._heating_started = None
        self._error = False
        self._error_message = ""
        self._heating_check_enabled = heating_check_enabled
        self._heating_error_active = False
        self._aqara_expected = None
        self._aqara_generation = 0
        self._aqara_task = None
        self._aqara_tasks = set()
        self._aqara_command_lock = asyncio.Lock()
        self._monitor_timer_unsub = None
        self._monitor_log = []
        self._monitor_started_at = None
        self._monitor_mode = None
        self._monitor_stage = None
        self._monitor_previous_temperature = None
        self._monitor_previous_time = None
        self._monitor_initial_trend = None
        self._monitor_restart_count = 0
        self._monitor_read_retries = 0
        self._unsub_check_climate = None
        self._started = False

    @property
    def extra_state_attributes(self):
        return {
            "window_open": self._window_open,
            "valve_open": self._valve_open,
            "external_temperature_sensor": self._external_temp_sensor,
            "external_window_sensor": self._external_window_sensor,
            "global_heating_entity": self._global_heating_entity,
            "external_climate": self._external_climate,
            "external_temperature_select": self._external_temperature_select,
            "external_temperature_input": self._external_temperature_number,
            "external_temperature_initialized": self._external_temperature_initialized,
            "histeresis": self._histeresis,
            "heating_started": self._heating_started,
            "error": self._error,
            "error_message": self._error_message,
            "heating_check_enabled": self._heating_check_enabled,
            "monitoring_log": "\\n".join(self._monitor_log),
            "monitoring_log_entries": list(self._monitor_log),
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
            # Explicitly turning a failed thermostat back on acknowledges the
            # latched error, just like Boost. The normal controller then decides
            # whether heating is actually required.
            if (
                hvac_mode == "heat"
                and self._hvac_mode == "off"
                and self._heating_error_active
            ):
                self._logger.info(
                    "Ręczne włączenie %s: kasuję zatrzaśnięty błąd ogrzewania",
                    self.entity_id,
                )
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
            self._target_temperature = float(temperature)
            self.validate_and_write_to_ha()

    async def _external_temp_sensor_changed(self, entity_id, old_state, new_state):
        # ignoruj brak stanu
        if new_state is None:
            self._current_temperature = None
            if self._external_temperature_number is not None:
                await self._async_update_external_temperature(None)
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
        if self._external_temperature_number is not None:
            await self._async_update_external_temperature(new_val)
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
            self._logger.debug("Nie można sparsować stanu sensora '%s' jako float", raw_state)
            return None

    def _discover_external_temperature_controls(self):
        """Find optional external-temperature controls belonging to the configured valve."""
        registry = er.async_get(self.hass)
        climate_entry = registry.async_get(self._external_climate)
        if climate_entry is None or climate_entry.device_id is None:
            return None, None

        related_entries = [
            entry for entry in registry.entities.values()
            if entry.device_id == climate_entry.device_id
        ]
        select_entity = None
        number_entity = None

        for entry in related_entries:
            if entry.domain == "select":
                state = self.hass.states.get(entry.entity_id)
                options = state.attributes.get("options", []) if state else []
                normalized_options = {str(option).lower() for option in options}
                if {"internal", "external"}.issubset(normalized_options):
                    if select_entity is not None:
                        self._logger.warning(
                            "Wykryto więcej niż jedną encję select internal/external dla %s; "
                            "automatyczna obsługa temperatury zewnętrznej pominięta",
                            self._external_climate,
                        )
                        return None, None
                    select_entity = entry.entity_id
            elif (
                entry.domain == "number"
                and entry.entity_id.lower().endswith("_external_temperature_input")
            ):
                if number_entity is not None:
                    self._logger.warning(
                        "Wykryto więcej niż jedną encję external_temperature_input dla %s; "
                        "automatyczna obsługa temperatury zewnętrznej pominięta",
                        self._external_climate,
                    )
                    return None, None
                number_entity = entry.entity_id

        if select_entity is None or number_entity is None:
            return None, None
        return select_entity, number_entity

    async def _async_setup_external_temperature(self):
        """Enable and initialize external sensing when the valve exposes both controls."""
        self._external_temperature_initialized = False
        select_entity, number_entity = self._discover_external_temperature_controls()
        if select_entity is None or number_entity is None:
            self._logger.debug(
                "Nie znaleziono jeszcze kompletu encji zewnętrznego pomiaru dla %s",
                self._external_climate,
            )
            return False

        self._external_temperature_select = select_entity
        self._external_temperature_number = number_entity
        self._logger.info(
            "Wykryto obsługę temperatury zewnętrznej: select=%s, number=%s",
            select_entity,
            number_entity,
        )

        if self._current_temperature is None:
            await self._async_fail_monitor(
                "Niedostępny czujnik temperatury pomieszczenia wymagany przez zewnętrzny pomiar zaworu"
            )
            return True

        try:
            async with self._external_temperature_lock:
                select_state = self.hass.states.get(select_entity)
                if select_state is None or select_state.state != "external":
                    await self.hass.services.async_call(
                        "select",
                        "select_option",
                        {"entity_id": select_entity, "option": "external"},
                    )
                await self._async_write_external_temperature(self._current_temperature)
            self._external_temperature_initialized = True
            self._logger.info(
                "Włączono zewnętrzny pomiar temperatury dla %s; wartość początkowa %.2f°C",
                self._external_climate,
                self._current_temperature,
            )
        except asyncio.CancelledError:
            raise
        except Exception as err:
            self._external_temperature_initialized = False
            self._logger.exception(
                "Nie udało się uruchomić zewnętrznego pomiaru temperatury dla %s",
                self._external_climate,
            )
            await self._async_fail_monitor(
                f"Nie udało się skonfigurować zewnętrznego pomiaru temperatury: {err}"
            )
        return True

    def _schedule_external_temperature_discovery(self, delay: int):
        """Schedule one retry for optional external-temperature entity discovery."""
        if callable(self._external_discovery_unsub):
            self._external_discovery_unsub()
            self._external_discovery_unsub = None

        @callback
        def _run_discovery_retry(now):
            self._external_discovery_unsub = None
            self.hass.async_create_task(self._async_retry_external_temperature_discovery())

        self._external_discovery_unsub = async_call_later(
            self.hass, delay, _run_discovery_retry
        )

    async def _async_retry_external_temperature_discovery(self):
        """Retry optional entity discovery: minutely first, then hourly."""
        if self._external_temperature_number is not None:
            return

        self._logger.debug(
            "Ponawianie wykrywania encji zewnętrznego pomiaru dla %s",
            self._external_climate,
        )
        if await self._async_setup_external_temperature():
            self._logger.info(
                "Wykrywanie zewnętrznego pomiaru zakończone sukcesem dla %s",
                self._external_climate,
            )
            self._external_discovery_minute_retries = 0
            self._external_discovery_hourly_retries = 0
            return

        if self._external_discovery_minute_retries < 10:
            self._external_discovery_minute_retries += 1
            self._logger.debug(
                "Brak encji zewnętrznego pomiaru dla %s; próba minutowa %s/10",
                self._external_climate,
                self._external_discovery_minute_retries,
            )
            self._schedule_external_temperature_discovery(60)
            return

        if self._external_discovery_hourly_retries < 10:
            self._external_discovery_hourly_retries += 1
            self._logger.info(
                "Brak encji zewnętrznego pomiaru dla %s; próba godzinowa %s/10",
                self._external_climate,
                self._external_discovery_hourly_retries,
            )
            self._schedule_external_temperature_discovery(3600)
            return

        self._logger.info(
            "Zakończono wykrywanie opcjonalnych encji zewnętrznego pomiaru dla %s; "
            "pozostaje standardowe sterowanie climate",
            self._external_climate,
        )

    def _cancel_external_temperature_discovery(self):
        """Cancel any pending optional external-temperature discovery retry."""
        if callable(self._external_discovery_unsub):
            self._external_discovery_unsub()
            self._external_discovery_unsub = None

    async def _async_write_external_temperature(self, temperature: float):
        """Send a valid room-temperature reading to the valve's external input."""
        if temperature is None or not 0 <= float(temperature) <= 55:
            raise ValueError("Temperatura zewnętrzna musi mieścić się w zakresie 0–55°C")
        await self.hass.services.async_call(
            "number",
            "set_value",
            {
                "entity_id": self._external_temperature_number,
                "value": float(temperature),
            },
        )

    async def _async_update_external_temperature(self, temperature: float | None):
        """Keep the valve's external input synchronized with the room sensor."""
        if self._heating_error_active:
            return
        if temperature is None:
            await self._async_fail_monitor(
                "Niedostępny czujnik temperatury pomieszczenia używany przez zawór"
            )
            return
        try:
            async with self._external_temperature_lock:
                await self._async_write_external_temperature(temperature)
            self._logger.debug(
                "Zaktualizowano zewnętrzną temperaturę zaworu %s: %.2f°C",
                self._external_climate,
                temperature,
            )
        except asyncio.CancelledError:
            raise
        except Exception as err:
            self._logger.exception(
                "Nie udało się zaktualizować zewnętrznej temperatury zaworu %s",
                self._external_climate,
            )
            await self._async_fail_monitor(
                f"Nie udało się przekazać temperatury do zaworu: {err}"
            )

    def _schedule_initialization_retry(self):
        """Schedule the next required-sensor initialization attempt."""
        if callable(self._initialization_unsub):
            self._initialization_unsub()
            self._initialization_unsub = None

        @callback
        def _run_initialization_retry(now):
            self._initialization_unsub = None
            self.hass.async_create_task(self._async_initialize())

        self._initialization_unsub = async_call_later(
            self.hass, INITIALIZATION_RETRY_INTERVAL_SECONDS,
            _run_initialization_retry,
        )

    async def _async_initialize(self):
        """Wait for the required room-temperature sensor before starting control."""
        if self._started or self._heating_error_active:
            return

        temp_state = (
            self.hass.states.get(self._external_temp_sensor)
            if self._external_temp_sensor else None
        )
        temperature = (
            self._parse_sensor_state(temp_state.state)
            if temp_state is not None else None
        )

        if temperature is None:
            if self._initialization_retries < INITIALIZATION_RETRIES:
                self._initialization_retries += 1
                self._logger.warning(
                    "Inicjalizacja %s: czujnik temperatury %s jest niedostępny; "
                    "ponowienie %s/%s za %s s",
                    self.entity_id,
                    self._external_temp_sensor,
                    self._initialization_retries,
                    INITIALIZATION_RETRIES,
                    INITIALIZATION_RETRY_INTERVAL_SECONDS,
                )
                self._schedule_initialization_retry()
                return

            await self._async_fail_monitor(
                "Niedostępny czujnik temperatury pomieszczenia po "
                f"{INITIALIZATION_RETRIES} ponowieniach inicjalizacji"
            )
            return

        self._current_temperature = temperature
        self._started = True
        self._logger.info(
            "Inicjalizacja %s zakończona; czujnik %s dostępny, temperatura %.2f°C",
            self.entity_id,
            self._external_temp_sensor,
            temperature,
        )

        if self._external_temp_sensor is not None:
            self._unsub_external_temp_sensor = async_track_state_change_event(
                self.hass,
                self._external_temp_sensor,
                self._handle_external_temp_sensor_event,
            )

        # Optional external-temperature controls have their own discovery retries.
        if not await self._async_setup_external_temperature():
            self._schedule_external_temperature_discovery(60)

        if self._external_window_sensor is not None:
            window_state = self.hass.states.get(self._external_window_sensor)
            self._window_open = (
                window_state.state != "off" if window_state is not None else False
            )
            self._unsub_external_window_sensor = async_track_state_change_event(
                self.hass,
                self._external_window_sensor,
                self._handle_external_window_sensor_event,
            )

        if self._global_heating_entity is not None:
            self._unsub_global_heating = async_track_state_change_event(
                self.hass,
                self._global_heating_entity,
                self._handle_global_heating_event,
            )

        self.validate_and_write_to_ha()
        self._unsub_check_climate = event.async_track_time_interval(
            self.hass, self.check_climate,
            timedelta(seconds=AQARA_STATE_TIMEOUT_SECONDS),
        )

    async def async_will_remove_from_hass(self):
        """Wywoływane przy usuwaniu encji — odsubskrybuj listener."""
        if callable(self._initialization_unsub):
            self._initialization_unsub()
            self._initialization_unsub = None
        self._cancel_external_temperature_discovery()
        if callable(self._unsub_external_temp_sensor):
            try:
                self._unsub_external_temp_sensor()
            except Exception as err:
                self._logger.exception("Błąd przy odsubskrybowaniu listenera czujnika temperature=y: %s", err)
            finally:
                self._unsub_external_temp_sensor = None
        if callable(self._unsub_external_window_sensor):
            try:
                self._unsub_external_window_sensor()
            except Exception as err:
                self._logger.exception("Błąd przy odsubskrybowaniu listenera czujnika okna: %s", err)
            finally:
                self._unsub_external_window_sensor = None
        self._logger.info("Zatrzymywanie encji %s; anulowanie zadań diagnostycznych", self.entity_id)
        self._cancel_heating_check()
        pending_tasks = list(self._aqara_tasks)
        for task in pending_tasks:
            task.cancel()
        if pending_tasks:
            await asyncio.gather(*pending_tasks, return_exceptions=True)
        self._aqara_tasks.clear()
        if callable(self._unsub_global_heating):
            self._unsub_global_heating()
            self._unsub_global_heating = None
        if callable(self._unsub_check_climate):
            self._unsub_check_climate()
            self._unsub_check_climate = None


    async def async_added_to_hass(self):
        # RestoreEntity must be initialized before restoring the previous target.
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            restored_temperature = self._parse_sensor_state(
                last_state.attributes.get("temperature")
            )
            if restored_temperature is not None:
                self._target_temperature = restored_temperature

        # A latched error is intentionally cleared on HA startup and integration reload.
        self._error = False
        self._error_message = ""
        self._heating_error_active = False
        self._logger.info(
            "Encja %s załadowana; rozpoczynam inicjalizację wymaganych czujników",
            self.entity_id,
        )

        # No heating decisions, valve commands, or watchdog checks run until the
        # required room-temperature sensor has a valid numeric state.
        await self._async_initialize()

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

    def _append_monitor_log(self, message: str):
        """Append one diagnostic event and immediately expose it in HA."""
        timestamp = dt_util.now().strftime("%d.%m.%Y %H:%M:%S")
        self._monitor_log.append(f"[{timestamp}] {str(message)}")
        self.synchronize_ha()

    def _reset_monitor_log(self):
        """Start a fresh visible log for a new heating/non-heating cycle."""
        self._monitor_log = []
        self.synchronize_ha()

    def _monitor_elapsed_minutes(self) -> int:
        if self._monitor_started_at is None:
            return 0
        return max(0, round((dt_util.utcnow() - self._monitor_started_at).total_seconds() / 60))

    def _cancel_heating_check(self):
        """Cancel diagnostic timers and invalidate pending Aqara operations."""
        for attr in ("_heating_check_unsub", "_heating_initial_trend_unsub",
                     "_heating_sample_unsub", "_monitor_timer_unsub"):
            unsub = getattr(self, attr, None)
            if callable(unsub):
                unsub()
            setattr(self, attr, None)
        self._aqara_generation += 1
        # Invalidate old work but do not cancel a service call already in flight.
        # The command lock lets it finish before a newer command is dispatched.
        self._aqara_task = None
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
        generation = self._aqara_generation
        self._monitor_mode = monitor_mode
        self._monitor_restart_count = 0
        task = self.hass.async_create_task(
            self._async_verify_aqara(target, generation, monitor_mode)
        )
        self._aqara_task = task
        self._aqara_tasks.add(task)
        task.add_done_callback(self._aqara_tasks.discard)

    async def _async_send_aqara(self, target: float, generation: int | None = None):
        """Serialize commands and discard operations invalidated while waiting."""
        async with self._aqara_command_lock:
            if generation is not None and generation != self._aqara_generation:
                self._logger.debug("Pominięto nieaktualną komendę Aqara %.1f°C (generacja %s, bieżąca %s)", target, generation, self._aqara_generation)
                return False
            self._logger.info("Wysyłanie komendy Aqara %.1f°C do %s (generacja %s)", target, self._external_climate, generation)
            await self.hass.services.async_call(
                "climate", "set_temperature",
                {"entity_id": self._external_climate, "temperature": float(target)},
            )
            state = self.hass.states.get(self._external_climate)
            actual = state.attributes.get("temperature") if state else None
            self._logger.debug("Usługa Aqara zakończona dla %s; stan=%s, temperatura=%s", self._external_climate, state.state if state else None, actual)
        return True

    def _aqara_matches(self, target: float) -> bool:
        state = self.hass.states.get(self._external_climate)
        if state is None:
            return False

        # For the safe 5°C setpoint, only the reported temperature matters.
        # For the active 30°C setpoint, Aqara must also report HVAC state "heat".
        if isclose(target, 30.0, abs_tol=0.001) and state.state != "heat":
            return False

        actual = self._parse_sensor_state(state.attributes.get("temperature"))
        return actual is not None and abs(actual - target) <= AQARA_TARGET_TOLERANCE

    async def _async_wait_aqara_report(self, target: float, generation: int) -> bool:
        deadline = dt_util.utcnow() + timedelta(seconds=AQARA_STATE_TIMEOUT_SECONDS)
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
        last_send_error = None
        try:
            for attempt in range(AQARA_COMMAND_ATTEMPTS):
                self._append_monitor_log(
                    f"Mechanizm A - próba {attempt + 1}/{AQARA_COMMAND_ATTEMPTS}: ustawienie {target:.1f}°C"
                )
                self._logger.debug("Mechanizm A: próba %s/%s, cel %.1f°C, tryb monitoringu=%s", attempt + 1, AQARA_COMMAND_ATTEMPTS, target, monitor_mode)
                if generation != self._aqara_generation or self._heating_error_active:
                    return
                if monitor_mode and not self._monitor_operation_is_current(monitor_mode):
                    self._logger.info(
                        "Mechanizm A: operacja %s dla %s przestała być aktualna; kończę monitoring",
                        monitor_mode,
                        self.entity_id,
                    )
                    self._finish_thermal_monitor()
                    return
                try:
                    sent = await self._async_send_aqara(target, generation)
                    if not sent:
                        return
                    last_send_error = None
                except asyncio.CancelledError:
                    raise
                except Exception as err:
                    last_send_error = err
                    self._append_monitor_log(f"Mechanizm A - błąd wysłania komendy: {err}")
                    self._logger.warning(
                        "Nie udało się wysłać komendy Aqara (%s/%s) dla %s: %s",
                        attempt + 1,
                        AQARA_COMMAND_ATTEMPTS,
                        self.entity_id,
                        err,
                    )
                else:
                    confirmed = await self._async_wait_aqara_report(target, generation)
                    state = self.hass.states.get(self._external_climate)
                    actual = state.attributes.get("temperature") if state else None
                    self._append_monitor_log(
                        f"Mechanizm A - weryfikacja próby {attempt + 1}: "
                        f"{'potwierdzono' if confirmed else 'brak potwierdzenia'}, "
                        f"odczyt {actual if actual is not None else 'brak'}°C, oczekiwano {target:.1f}°C"
                    )
                    self._logger.debug("Mechanizm A: wynik próby %s/%s: potwierdzenie=%s, odczyt=%s°C, oczekiwano=%.1f°C", attempt + 1, AQARA_COMMAND_ATTEMPTS, confirmed, actual, target)
                    if confirmed:
                        self._logger.info("Mechanizm A: potwierdzono %.1f°C dla %s", target, self.entity_id)
                        if (
                            generation == self._aqara_generation
                            and monitor_mode
                            and self._heating_check_enabled
                        ):
                            self._start_thermal_monitor(monitor_mode, generation)
                        elif generation == self._aqara_generation:
                            self._monitor_mode = None
                        return
                if generation != self._aqara_generation or self._heating_error_active:
                    return
                if attempt < AQARA_COMMAND_ATTEMPTS - 1:
                    # Keep retry starts approximately one minute apart.
                    await asyncio.sleep(
                        AQARA_COMMAND_INTERVAL_SECONDS
                        if last_send_error is not None
                        else AQARA_COMMAND_INTERVAL_SECONDS - AQARA_STATE_TIMEOUT_SECONDS
                    )
            if generation == self._aqara_generation:
                message = (
                    "Błąd komunikacji z termostatem Aqara"
                    if last_send_error is not None
                    else "Aqara nie przyjęła oczekiwanej wartości zadanej"
                )
                await self._async_fail_monitor(message)
        except asyncio.CancelledError:
            raise
        except Exception:
            self._logger.exception("Błąd monitorowania Aqary dla %s", self.entity_id)
            if generation == self._aqara_generation:
                await self._async_fail_monitor("Błąd komunikacji z termostatem Aqara")

    def _start_thermal_monitor(self, mode: str, generation: int):
        if generation != self._aqara_generation or self._heating_error_active:
            return
        self._logger.info("Mechanizm B: start diagnostyki (%s) dla %s", mode, self.entity_id)
        self._monitor_mode = mode
        self._monitor_stage = "zero"
        self._monitor_previous_temperature = None
        self._monitor_previous_time = None
        self._monitor_initial_trend = None
        self._monitor_read_retries = 0
        self._monitor_started_at = dt_util.utcnow()
        self._append_monitor_log(
            f"Start monitoringu reakcji termicznej: {'grzanie' if mode == 'heating' else 'zaprzestanie grzania'}"
        )
        self._schedule_monitor_check(0, self._async_monitor_zero, generation)

    def _schedule_monitor_check(self, delay: int, method, generation: int):
        if callable(self._monitor_timer_unsub):
            self._monitor_timer_unsub()

        @callback
        def _run_monitor_check(now):
            if generation != self._aqara_generation or self._heating_error_active:
                return
            if self._monitor_mode is None or not self._monitor_operation_is_current(self._monitor_mode):
                self._logger.info(
                    "Mechanizm B: operacja monitorowana dla %s przestała być aktualna przed punktem kontrolnym",
                    self.entity_id,
                )
                self._finish_thermal_monitor()
                return
            self.hass.async_create_task(method(generation))

        self._monitor_timer_unsub = async_call_later(
            self.hass, delay, _run_monitor_check
        )

    def _monitor_operation_is_current(self, mode: str) -> bool:
        """Return whether the operation being monitored is still requested."""
        if self._monitor_mode != mode or self._heating_error_active:
            return False
        if mode == "heating":
            return (
                self._hvac_mode == "heat"
                and self._hvac_action == "heating"
                and self._aqara_expected == 30.0
                and not self._window_open
            )
        if mode == "cooling":
            return (
                self._hvac_mode == "heat"
                and self._hvac_action != "heating"
                and self._aqara_expected == 5.0
            )
        return False

    async def _async_monitor_temperature(self, generation: int, retry_method):
        if generation != self._aqara_generation or self._heating_error_active:
            return None
        if self._monitor_mode is None or not self._monitor_operation_is_current(self._monitor_mode):
            self._logger.info(
                "Mechanizm B: operacja monitorowana dla %s nie jest już aktualna; kończę monitoring",
                self.entity_id,
            )
            self._finish_thermal_monitor()
            return None
        value = self._current_temperature
        if value is not None:
            self._monitor_read_retries = 0
            return float(value)
        if self._monitor_read_retries < TEMPERATURE_READ_RETRIES:
            self._monitor_read_retries += 1
            self._append_monitor_log(
                f"{self._monitor_elapsed_minutes()} minuta - brak odczytu temperatury; "
                f"ponowienie {self._monitor_read_retries}/{TEMPERATURE_READ_RETRIES} za 1 minutę"
            )
            self._logger.warning("Mechanizm B: brak temperatury dla %s; ponowienie %s/%s za 60 s", self.entity_id, self._monitor_read_retries, TEMPERATURE_READ_RETRIES)
            self._schedule_monitor_check(60, retry_method, generation)
            return None
        self._append_monitor_log(
            f"{self._monitor_elapsed_minutes()} minuta - błąd: brak odczytu temperatury po "
            f"{TEMPERATURE_READ_RETRIES} ponowieniach"
        )
        await self._async_fail_monitor(f"Brak odczytu temperatury po {TEMPERATURE_READ_RETRIES} ponowieniach")
        return None

    async def _async_monitor_zero(self, generation: int):
        self._monitor_timer_unsub = None
        value = await self._async_monitor_temperature(generation, self._async_monitor_zero)
        if value is None:
            return
        self._monitor_previous_temperature = value
        self._monitor_previous_time = dt_util.utcnow()
        self._append_monitor_log(f"0 minuta - temperatura początkowa: {value:.4f}°C")
        self._logger.debug("Mechanizm B: punkt 0 min, temperatura=%.5f°C, czas=%s", value, self._monitor_previous_time.isoformat())
        self._monitor_stage = "ten"
        self._schedule_monitor_check(600, self._async_monitor_ten, generation)

    def _monitor_trend(self, value: float):
        if self._monitor_previous_temperature is None or self._monitor_previous_time is None:
            return None
        elapsed = (dt_util.utcnow() - self._monitor_previous_time).total_seconds()
        if elapsed <= 0:
            return None
        # Keep full calculation precision for comparisons; do not round first.
        return (value - self._monitor_previous_temperature) * 1800 / elapsed

    async def _async_monitor_ten(self, generation: int):
        self._monitor_timer_unsub = None
        value = await self._async_monitor_temperature(generation, self._async_monitor_ten)
        if value is None:
            return
        self._monitor_initial_trend = self._monitor_trend(value)
        self._append_monitor_log(
            f"{self._monitor_elapsed_minutes()} minuta - pomiar trendu: "
            f"{self._monitor_initial_trend:.4f}°C/30 min"
            if self._monitor_initial_trend is not None
            else f"{self._monitor_elapsed_minutes()} minuta - nie można obliczyć trendu początkowego"
        )
        self._logger.debug("Mechanizm B: punkt 10 min, temperatura=%.5f°C, czas=%s, trend początkowy=%s°C/30 min", value, dt_util.utcnow().isoformat(), self._monitor_initial_trend)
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
        self._append_monitor_log(
            f"{self._monitor_elapsed_minutes()} minuta - pomiar trendu: {trend:.4f}°C/30 min "
            f"(temperatura {value:.4f}°C, trend początkowy {initial:.4f}°C/30 min)"
        )
        self._monitor_previous_temperature = value
        self._monitor_previous_time = dt_util.utcnow()
        if self._monitor_mode == "cooling":
            if trend > DEFAULT_EXPECTED_TREND:
                self._append_monitor_log("30 minuta - weryfikacja: nieprawidłowa reakcja, temperatura nie spada po wyłączeniu grzania")
                await self._async_fail_monitor("Temperatura nie spada po wyłączeniu grzania")
            elif trend < initial:
                self._append_monitor_log("30 minuta - weryfikacja: reakcja na zaprzestanie grzania prawidłowa")
                self._finish_thermal_monitor()
            else:
                self._append_monitor_log("30 minuta - weryfikacja: reakcja niewystarczająca, rozpoczynam odzyskiwanie Aqary")
                await self._recover_aqara(generation, no_error_after_limit=True)
            return
        if trend > initial and trend >= DEFAULT_EXPECTED_TREND:
            self._append_monitor_log("30 minuta - weryfikacja: reakcja na grzanie prawidłowa")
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
        self._append_monitor_log(
            f"{self._monitor_elapsed_minutes()} minuta - pomiar trendu: {trend:.4f}°C/30 min "
            f"(temperatura {value:.4f}°C)"
        )
        self._monitor_previous_temperature = value
        self._monitor_previous_time = dt_util.utcnow()
        # The first later-stage check is the 60-minute checkpoint and
        # keeps the 50% threshold even if temperature-read retries delayed it.
        threshold = DEFAULT_EXPECTED_TREND * (
            0.5 if self._monitor_stage == "sixty" else 1.0
        )
        if trend < threshold:
            self._append_monitor_log(
                f"{self._monitor_elapsed_minutes()} minuta - weryfikacja: trend poniżej progu "
                f"{threshold:.4f}°C/30 min; rozpoczynam odzyskiwanie Aqary"
            )
            await self._recover_aqara(generation)
            return
        self._append_monitor_log(
            f"{self._monitor_elapsed_minutes()} minuta - weryfikacja: reakcja prawidłowa "
            f"(trend {trend:.4f}°C/30 min, wymagane co najmniej {threshold:.4f}°C/30 min)"
        )
        self._monitor_stage = "later"
        self._schedule_monitor_check(1800, self._async_monitor_heating_later, generation)

    def _finish_thermal_monitor(self):
        if self._monitor_mode is not None:
            if self._monitor_started_at is not None:
                mode_label = "grzanie" if self._monitor_mode == "heating" else "zaprzestanie grzania"
                self._append_monitor_log(f"Koniec monitoringu reakcji termicznej: {mode_label}")
            self._logger.info("Mechanizm B: diagnostyka zakończona dla %s", self.entity_id)
        if callable(self._monitor_timer_unsub):
            self._monitor_timer_unsub()
        self._monitor_timer_unsub = None
        self._monitor_mode = None
        self._monitor_stage = None
        self._monitor_previous_temperature = None
        self._monitor_previous_time = None
        self._monitor_initial_trend = None
        self._monitor_read_retries = 0
        self._monitor_started_at = None

    async def _recover_aqara(self, generation: int, no_error_after_limit: bool = False):
        if generation != self._aqara_generation or self._heating_error_active:
            return
        if self._monitor_restart_count >= AQARA_MAX_RECOVERY_RESTARTS:
            if no_error_after_limit:
                self._finish_thermal_monitor()
            else:
                await self._async_fail_monitor("Brak oczekiwanej reakcji termicznej po resecie Aqary")
            return
        self._monitor_restart_count += 1
        self._append_monitor_log(
            f"Odzyskiwanie Aqary {self._monitor_restart_count}/{AQARA_MAX_RECOVERY_RESTARTS}: rozpoczynam sekwencję resetującą"
        )
        self._logger.warning("Mechanizm B: rozpoczynam sekwencję odzyskiwania %s/%s dla %s", self._monitor_restart_count, AQARA_MAX_RECOVERY_RESTARTS, self.entity_id)
        try:
            opposite = 5.0 if self._aqara_expected == 30.0 else 30.0
            self._logger.debug("Odzyskiwanie Aqary: impuls przeciwny %.1f°C; bieżące żądanie=%s", opposite, self._aqara_expected)
            sent = await self._async_send_aqara(opposite, generation)
            if not sent:
                return
            await asyncio.sleep(AQARA_RECOVERY_PULSE_SECONDS)
            if generation != self._aqara_generation or self._heating_error_active:
                return
            if self._monitor_mode is None or not self._monitor_operation_is_current(self._monitor_mode):
                self._logger.info(
                    "Odzyskiwanie Aqary przerwane dla %s: monitorowana operacja nie jest już aktualna",
                    self.entity_id,
                )
                self._finish_thermal_monitor()
                return
            target = 30.0 if self._hvac_action == "heating" and self._hvac_mode == "heat" else 5.0
            self._logger.debug("Odzyskiwanie Aqary: po impulsie aktualny stan regulatora wymaga %.1f°C", target)
            self._aqara_expected = target
            # Reuse the full Mechanism A retry/confirmation policy after recovery.
            await self._async_verify_aqara(
                target, generation, "heating" if target == 30.0 else "cooling"
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            self._logger.exception("Sekwencja resetująca Aqary nie powiodła się dla %s", self.entity_id)
            await self._async_fail_monitor("Nie udało się wykonać sekwencji resetującej Aqarę")

    async def _async_fail_monitor(self, message: str):
        self._logger.error("Blokada ogrzewania dla %s: %s", self.entity_id, message)
        self._append_monitor_log(f"Wynik monitoringu: BŁĄD - {message}")
        self._error = True
        self._error_message = message
        self._heating_error_active = True
        self._hvac_mode = "off"
        self._hvac_action = "off"
        self._valve_open = False
        self._heating_started = None
        self._aqara_expected = 5.0
        self._finish_thermal_monitor()
        self._aqara_generation += 1
        task = self._aqara_task
        self._aqara_task = None
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()
        # A latched failure must leave the physical valve in the safe closed state.
        # Keep the send generation-bound so a later explicit Boost cannot be
        # overwritten by this delayed emergency command.
        failure_generation = self._aqara_generation
        try:
            await self._async_send_aqara(5.0, failure_generation)
        except Exception:
            self._logger.exception("Nie udało się wysłać bezpiecznej wartości 5°C po błędzie")
        self.synchronize_ha()

    def heat_off(self):
        was_heating = self._hvac_action == "heating"
        was_valve_open = self._valve_open is True or was_heating
        if was_valve_open:
            self._reset_monitor_log()
        self._hvac_action = "off"
        self._heating_started = None
        self._valve_open = False
        if not self._heating_error_active and (was_valve_open or self._aqara_expected != 5.0):
            self._start_aqara_operation(5.0, "cooling" if was_valve_open else None)

    def heat_stop(self):
        was_heating = self._hvac_action == "heating"
        was_valve_open = self._valve_open is True or was_heating
        if was_valve_open:
            self._reset_monitor_log()
        self._hvac_action = "idle"
        self._heating_started = None
        self._valve_open = False
        if not self._heating_error_active and (was_valve_open or self._aqara_expected != 5.0):
            self._start_aqara_operation(5.0, "cooling" if was_valve_open else None)

    def heat_target_reached(self):
        """Stop requesting heat at the target while keeping the valve open."""
        if self._hvac_action == "heating":
            self._append_monitor_log(
                "Osiągnięto temperaturę zadaną; kończę zgłaszanie zapotrzebowania, "
                "pozostawiam zawór otwarty"
            )
        # Invalidate any pending heating verification/monitoring without
        # sending the closing command (5°C). The valve remains at 30°C.
        self._finish_thermal_monitor()
        self._cancel_heating_check()
        self._hvac_action = "idle"
        self._heating_started = None
        self._valve_open = True

    def heat_start(self):
        if self._heating_error_active:
            return
        if self._hvac_action == "heating" and self._aqara_expected == 30.0:
            return
        self._reset_monitor_log()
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
            if not self._started:
                return

            # Explicit stop conditions must be processed even if the room
            # temperature sensor is unavailable.
            if self._hvac_mode != "heat":
                self.heat_off()
                return

            if self._heating_error_active:
                return

            # Otwarte okno zawsze zamyka zawór, także przy braku temperatury.
            if self._window_open:
                self.heat_stop()
                return

            # Bez temperatury nie podejmujemy nowej decyzji termicznej.
            # Aktywny monitoring ma własne, ograniczone ponowienia odczytu.
            if self._current_temperature is None:
                return

            # Dopiero po przekroczeniu temperatury zadanej o histerezę
            # zamykamy zawór, i tylko gdy globalne ogrzewanie nadal pracuje.
            if (
                self._current_temperature >= self._target_temperature + self._histeresis
                and self._main_heating() is True
            ):
                self.heat_stop()
                return

            # Osiągnięcie samej temperatury zadanej kończy zgłaszanie
            # zapotrzebowania, ale nie zamyka fizycznego zaworu.
            if (
                self._hvac_action == "heating"
                and self._current_temperature >= self._target_temperature
            ):
                self.heat_target_reached()
                return

            # Rozpoczynamy grzanie ponownie po spadku poniżej dolnego progu.
            if self._hvac_action in ["idle", "off"]:
                if self._current_temperature < self._target_temperature - self._histeresis:
                    self.heat_start()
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
            self._logger.exception("Błąd podczas oceny stanu ogrzewania dla %s: %s", self.entity_id, err)
            self._hvac_action = "idle"

        finally:
            # odśwież HA
            self.synchronize_ha()

    def synchronize_ha(self):
        self.async_write_ha_state()
        async_dispatcher_send(self.hass, self._external_climate+ "update_signal")

    async def check_climate(self, now):
        """Fallback watchdog; it never competes with an active A/B operation."""
        if not self._started or self._heating_error_active:
            return
        if self._aqara_task is not None and not self._aqara_task.done():
            return
        if self._monitor_mode is not None:
            return
        # The physical valve state is independent of the current heat demand.
        expected = 30.0 if self._valve_open is True else 5.0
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
