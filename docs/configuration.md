# Konfiguracja Simplify Climate

Dokument opisuje pola konfiguracji i encje tworzone przez wersję 1.0.0 integracji.

## Wymagania

Przed dodaniem integracji przygotuj:

1. Encję \`climate\` sterującą fizycznym termostatem.
2. Encję \`sensor\` podającą temperaturę pomieszczenia jako wartość liczbową.
3. Encję \`binary_sensor\` reprezentującą globalne zapotrzebowanie na ciepło.

Opcjonalnie możesz przygotować:

- encję \`binary_sensor\` informującą o otwarciu okna;
- encję \`input_boolean\` pełniącą rolę głównego włącznika ogrzewania.

Wszystkie wskazane encje muszą istnieć w Home Assistant podczas zapisywania konfiguracji. Dla sensora temperatury wymagany jest poprawny odczyt liczbowy; integracja ponawia inicjalizację, jeśli czujnik nie jest jeszcze gotowy po uruchomieniu.

## Dodawanie instancji

Otwórz **Ustawienia → Urządzenia i usługi → Dodaj integrację → Simplify Climate**.

| Pole | Wymagane | Opis |
|---|---:|---|
| Nazwa urządzenia | Tak | Nazwa instancji używana w nazwach tworzonych encji. |
| Encja termostatu | Tak | Fizyczna encja \`climate\`, którą integracja będzie sterować. |
| Czujnik temperatury | Tak | Zewnętrzny sensor temperatury pomieszczenia (\`sensor\`). |
| Czujnik otwarcia okna | Nie | Sensor binarny; stan \`on\` oznacza otwarte okno i zatrzymuje grzanie. |
| Globalne zapotrzebowanie na ciepło | Tak | Sensor binarny używany do oceny, czy system centralnego ogrzewania nadal zgłasza zapotrzebowanie. |
| Główny włącznik ogrzewania | Nie | \`input_boolean\`; wpływa na wartość pomocniczego sensora \`heating\`. |
| Temperatura początkowa | Tak | Wartość początkowa temperatury zadanej i planowanej; zakres 5–30°C, krok 0,5°C. |

Każdy fizyczny termostat powinien mieć własną instancję Simplify Climate. Integracja identyfikuje wpis na podstawie wybranej encji termostatu i nie pozwala dodać jej drugi raz.

### Globalne zapotrzebowanie a główny włącznik

To dwa różne sygnały:

- **Globalne zapotrzebowanie na ciepło** (\`binary_sensor\`) jest wymagane. Przy temperaturze pomieszczenia równej lub wyższej od temperatury zadanej + histereza zawór zostanie zamknięty tylko wtedy, gdy ten sensor ma stan \`on\`. Stan \`off\` lub brak wiarygodnego stanu oznacza, że regulator nie zamknie zaworu z tego powodu.
- **Główny włącznik ogrzewania** (\`input_boolean\`) jest opcjonalny. Jest odczytywany przez pomocniczy sensor \`heating\`; gdy przełącznik ma stan \`off\`, sensor ten zwraca 0. Nie zastępuje on globalnej encji zapotrzebowania.

## Opcje istniejącej instancji

W **Ustawienia → Urządzenia i usługi → Simplify Climate → Konfiguruj** dostępne są:

| Opcja | Opis |
|---|---|
| Kontrola skuteczności grzania | Włącza lub wyłącza diagnostyczny Mechanizm B, który ocenia zmianę temperatury w czasie. |
| Globalne zapotrzebowanie na ciepło | Pozwala wskazać lub zmienić encję \`binary_sensor\` używaną przez regulator. |
| Główny włącznik ogrzewania | Opcjonalna encja \`input_boolean\` używana przez pomocniczy sensor \`heating\`. |
| Poziom logowania | Szczegółowość logów tej instancji: \`ERROR\`, \`WARNING\`, \`INFO\` lub \`DEBUG\`. |

Po zmianie opcji wpis integracji jest przeładowywany.

## Encje

Nazwy i identyfikatory zależą od nazwy instancji oraz źródłowego termostatu. Integracja tworzy następujące encje:

### 1. Temperatura zadana

Główna encja klimatu Simplify Climate. Jej temperatura docelowa jest wartością, według której regulator podejmuje decyzje o grzaniu. Obsługiwane tryby HVAC to \`heat\` i \`off\`.

Przy inicjalizacji regulator ustawia temperaturę początkową. Encja udostępnia atrybuty diagnostyczne, w tym:

- \`window_open\` — stan wykrytego czujnika okna;
- \`valve_open\` — logiczny stan zaworu;
- \`external_temperature_sensor\` — skonfigurowany czujnik temperatury;
- \`external_window_sensor\` — skonfigurowany czujnik okna;
- \`global_heating_entity\` — encja globalnego zapotrzebowania;
- \`external_temperature_initialized\` — czy opcjonalny mechanizm przekazywania temperatury do termostatu został zainicjalizowany;
- \`error\` i \`error_message\` — stan zatrzaśniętego błędu;
- \`heating_check_enabled\` — ustawienie kontroli skuteczności grzania;
- \`monitoring_log\` i \`monitoring_log_text\` — dziennik diagnostyczny;
- \`temperature_role: target\` — oznaczenie głównej encji regulatora.

### 2. Temperatura według planu

Druga encja klimatu przechowuje temperaturę planowaną. Zmiana jej temperatury aktualizuje zarówno wartość planu, jak i temperaturę zadaną głównego regulatora. Jest przeznaczona do współpracy z harmonogramami i automatyzacjami.

Atrybut \`temperature_role\` tej encji ma wartość \`planned\`.

### 3. Sensory pomocnicze

Integracja tworzy trzy sensory temperatury. Ich wartość nie jest zwykłym pomiarem temperatury przez cały czas — poza odpowiadającym im stanem pracy zwracają 0.

| Sensor | Kiedy zwraca temperaturę pomieszczenia | W pozostałych sytuacjach |
|---|---|---|
| \`heating\` | Gdy główny regulator zgłasza \`hvac_action: heating\` i opcjonalny główny włącznik nie jest wyłączony. | 0 |
| \`valve_open\` | Gdy zawór jest otwarty, pomieszczenie nie zgłasza grzania, a globalne zapotrzebowanie nie jest aktywne. | 0 |
| \`eco_heating\` | Gdy zawór jest otwarty, pomieszczenie nie zgłasza grzania, a globalne zapotrzebowanie ma stan \`on\`. | 0 |

Sensory mają atrybut \`info\` pomocny w diagnostyce oraz wskazują encję termostatu i globalnego zapotrzebowania.

### 4. Sensor błędu ogrzewania

Encja binarna z urządzeniową klasą problemu. Stan \`on\` oznacza aktywny, zatrzaśnięty błąd diagnostyczny. Atrybut \`error_message\` zawiera opis problemu, a \`simplify_climate_entity\` wskazuje odpowiadającą encję klimatu.

## Logika regulacji i zaworu

Histereza jest stała i wynosi 0,5°C.

- Poniżej temperatury zadanej − 0,5°C regulator rozpoczyna grzanie.
- Po osiągnięciu temperatury zadanej kończy zgłaszanie własnego zapotrzebowania, ale utrzymuje otwarty zawór.
- Po osiągnięciu temperatury zadanej + 0,5°C zamyka zawór, jeśli globalny sensor zapotrzebowania ma stan \`on\`.
- Gdy globalny sensor ma stan \`off\` albo jest niedostępny, samo przekroczenie górnego progu nie zamyka zaworu.
- Otwarte okno i tryb \`off\` zamykają zawór niezależnie od dostępności pomiaru temperatury.

Oznacza to, że \`hvac_action\` opisuje zapotrzebowanie pomieszczenia, a \`valve_open\` opisuje stan zaworu. Nie należy traktować ich jako zamiennych informacji.

## Boost i kasowanie błędu

Usługa \`simplify_climate.boost\` jest rejestrowana dla encji klimatu. Jej wywołanie:

1. kasuje zatrzaśnięty błąd diagnostyczny;
2. ustawia regulator w tryb \`heat\`;
3. ponownie ocenia warunki grzania.

Boost nie wymusza otwarcia zaworu, jeśli bieżące warunki nie wymagają grzania. Błąd można również potwierdzić przez ręczne przełączenie wyłączonej encji klimatu z powrotem na \`heat\`.

Ponowne uruchomienie Home Assistant lub przeładowanie wpisu integracji również kasuje zatrzaśnięty błąd.

## Integracja z zewnętrznym wejściem temperatury termostatu

Jeżeli fizyczny termostat udostępnia w Home Assistant odpowiednie encje powiązane z tym samym urządzeniem — selektor źródła z opcjami \`internal\` i \`external\` oraz wejście liczbowe o identyfikatorze kończącym się na \`_external_temperature_input\` — Simplify Climate może automatycznie wykryć tę funkcję.

Po wykryciu integracja przełącza termostat na pomiar zewnętrzny i przekazuje do niego odczyt z czujnika temperatury skonfigurowanego w Simplify Climate. Nie jest to bezpośrednie parowanie czujnika z termostatem. Brak tych opcjonalnych encji nie blokuje standardowego sterowania przez encję \`climate\`.

Szczegółowy opis mechanizmów A/B, inicjalizacji, diagnostyki i odzyskiwania komunikacji znajduje się w [dokumencie monitorowania Aqara](aqara-monitoring-recovery.md).

## Uwagi eksploatacyjne

- Warto sprawdzić zachowanie fizycznego termostatu przed użyciem integracji w instalacji grzewczej. W scenariuszu Aqara wartość 30°C jest używana do otwarcia zaworu, a 5°C do jego zamknięcia.
- Nie zmieniaj ręcznie dodatkowych encji urządzenia wykorzystywanych przez automatyczne wejście temperatury, gdy integracja nimi steruje.
- Po zmianie czujnika temperatury sprawdź, czy podaje wartość liczbową i czy nie przechodzi w stan \`unknown\` lub \`unavailable\`.
- Przy diagnozowaniu problemów można tymczasowo ustawić poziom logowania \`DEBUG\`, a po zebraniu danych wrócić do \`INFO\`.
