# Changelog

Notable changes to Simplify Climate are documented here.

## [1.0.0] - 2026-12-10

### Added
- Initial documented release of the Simplify Climate custom integration.
- Config-flow setup for a physical climate entity, room temperature sensor, global heating-demand binary sensor, and optional window and heating-enable entities.
- Separate climate entities for the active target temperature and the planned temperature.
- Auxiliary temperature sensors for active heating, an open valve without local heat demand, and eco heating.
- A binary sensor exposing a latched heating diagnostic error.
- Per-instance diagnostic log-level options.
- Thermostat command verification and optional thermal-response monitoring/recovery.
- Optional automatic use of a thermostat's external-temperature input when the required device entities are detected.

### Notes
- The release documentation describes the implementation currently present in the repository. Automated tests and a complete integration test plan are not included as completed release checks.
- Review [docs/configuration.md](docs/configuration.md) for setup requirements and behavior, and [docs/aqara-monitoring-recovery.md](docs/aqara-monitoring-recovery.md) for the Aqara monitoring/recovery details.
