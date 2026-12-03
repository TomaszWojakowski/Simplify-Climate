"""Constants for Simplify Climate."""

DOMAIN = "simplify_climate"

DEFAULT_INITIAL_TEMPERATURE = 20.0
DEFAULT_HEATING_CHECK_ENABLED = True

# Shared internal defaults for Aqara command verification and recovery.
AQARA_TARGET_TOLERANCE = 1.0
AQARA_STATE_TIMEOUT_SECONDS = 5
AQARA_COMMAND_ATTEMPTS = 6  # initial send + five retries
AQARA_COMMAND_INTERVAL_SECONDS = 60
AQARA_RECOVERY_PULSE_SECONDS = 7
AQARA_MAX_RECOVERY_RESTARTS = 1
TEMPERATURE_READ_RETRIES = 2

# Required-sensor startup initialization: immediate attempt + ten one-minute retries.
INITIALIZATION_RETRIES = 10
INITIALIZATION_RETRY_INTERVAL_SECONDS = 60

# Expected temperature trend, expressed in degrees Celsius per 30 minutes.
DEFAULT_EXPECTED_TREND = 0.3

# Per-config-entry diagnostic logging.
DEFAULT_LOG_LEVEL = "INFO"
LOG_LEVELS = {"ERROR": 40, "WARNING": 30, "INFO": 20, "DEBUG": 10}
