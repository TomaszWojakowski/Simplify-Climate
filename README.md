# Simplify Climate

**Simplify Climate** to integracja niestandardowa Home Assistant, która tworzy wirtualny regulator temperatury dla istniejącego termostatu. Oddziela decyzję o zapotrzebowaniu pomieszczenia na ciepło od fizycznego stanu zaworu i może korzystać z zewnętrznego czujnika temperatury.

Integracja została zaprojektowana z myślą o sterowaniu termostatami, w których skrajne wartości zadane służą do wymuszenia pełnego otwarcia lub zamknięcia zaworu (w konfiguracji zgodnej z Aqara: odpowiednio 30°C i 5°C). Przed użyciem z innym urządzeniem należy sprawdzić, czy jego zachowanie odpowiada temu modelowi.

## Najważniejsze możliwości

- Wirtualna encja klimatu z temperaturą zadaną i osobną encją temperatury według planu.
- Regulacja z histerezą 0,5°C.
- Osobny stan zapotrzebowania pomieszczenia na ciepło (\`hvac_action\`) i stan zaworu (\`valve_open\`).
- Opcjonalny czujnik otwarcia okna — otwarcie okna zatrzymuje grzanie i zamyka zawór.
- Wymagany zewnętrzny czujnik temperatury pomieszczenia.
- Wymagana encja binarna globalnego zapotrzebowania na ciepło.
- Opcjonalny główny przełącznik ogrzewania, wykorzystywany przez pomocniczy sensor zapotrzebowania.
- Opcjonalne automatyczne przekazywanie temperatury do wejścia zewnętrznego termostatu, jeśli integracja urządzenia udostępnia odpowiednie encje.
- Kontrola potwierdzenia poleceń termostatu oraz diagnostyka reakcji temperaturowej.
- Osobny poziom logowania dla każdej skonfigurowanej instancji.
- Diagnostyczny sensor błędu ogrzewania.

Szczegóły działania i ograniczenia opisano w [dokumentacji konfiguracji](docs/configuration.md) oraz [opisie monitorowania i odzyskiwania komunikacji z Aqara](docs/aqara-monitoring-recovery.md).

## Instalacja przez HACS

1. Otwórz **HACS** w Home Assistant.
2. Przejdź do **Integracje**.
3. Otwórz menu z trzema kropkami i wybierz **Repozytoria niestandardowe**.
4. Dodaj adres \`https://github.com/TomaszWojakowski/Simplify-Climate\` jako kategorię **Integration**.
5. Znajdź **Simplify Climate** w HACS i zainstaluj integrację.
6. Uruchom ponownie Home Assistant.

Jeśli repozytorium jest już dodane do HACS, wystarczy wyszukać integrację i ją zainstalować lub zaktualizować.

## Konfiguracja

Po restarcie:

1. Otwórz **Ustawienia → Urządzenia i usługi**.
2. Wybierz **Dodaj integrację**.
3. Wyszukaj **Simplify Climate**.
4. Wskaż nazwę instancji, encję fizycznego termostatu, czujnik temperatury oraz encję globalnego zapotrzebowania na ciepło.
5. Opcjonalnie wskaż czujnik okna i główny przełącznik ogrzewania.
6. Ustaw temperaturę początkową.

Każdy termostat/pomieszczenie należy skonfigurować jako osobną instancję integracji. Ta sama fizyczna encja termostatu nie może być dodana ponownie jako kolejna instancja. Po instalacji można zmienić część ustawień w opcjach wpisu integracji.

Pełny opis wymaganych encji i parametrów znajduje się w [dokumentacji konfiguracji](docs/configuration.md).

## Jak działa regulacja

- Gdy temperatura spadnie poniżej temperatury zadanej o 0,5°C, regulator rozpoczyna grzanie i otwiera zawór.
- Po osiągnięciu temperatury zadanej przestaje zgłaszać zapotrzebowanie na ciepło, ale pozostawia zawór otwarty.
- Po osiągnięciu temperatury zadanej + 0,5°C zawór jest zamykany tylko wtedy, gdy globalna encja zapotrzebowania na ciepło ma stan \`on\`.
- Otwarcie okna lub ręczne wyłączenie termostatu zamyka zawór niezależnie od odczytu temperatury.
- Stan zaworu jest udostępniany niezależnie od tego, czy pomieszczenie w danej chwili zgłasza zapotrzebowanie na ciepło.

W praktyce oznacza to, że \`hvac_action: idle\` nie musi oznaczać zamkniętego zaworu. Szczegóły wraz z tabelą stanów znajdują się w dokumentacji monitorowania Aqara.

## Encje tworzone przez integrację

Dla każdej instancji integracja tworzy:

- **Climate — temperatura zadana**: główna encja regulatora.
- **Climate — temperatura według planu**: osobna encja przechowująca temperaturę planowaną; ustawienie jej temperatury aktualizuje również temperaturę zadaną regulatora.
- **Sensor — heating**: temperatura pomieszczenia, gdy regulator zgłasza aktywne grzanie; w pozostałych sytuacjach wartość 0.
- **Sensor — valve open**: temperatura pomieszczenia, gdy zawór pozostaje otwarty, ale globalne zapotrzebowanie nie jest aktywne; w pozostałych sytuacjach wartość 0.
- **Sensor — eco heating**: temperatura pomieszczenia, gdy zawór pozostaje otwarty, a globalne zapotrzebowanie jest aktywne, mimo że samo pomieszczenie nie zgłasza grzania; w pozostałych sytuacjach wartość 0.
- **Binary sensor — heating error**: informacja o zatrzaśniętym błędzie diagnostyki ogrzewania.

Dokładne identyfikatory encji zależą od nazwy instancji i encji źródłowej. Home Assistant może również zachować wcześniej zarejestrowane identyfikatory.

## Usługa Boost

Integracja udostępnia usługę \`simplify_climate.boost\` dla encji klimatu. Boost kasuje zatrzaśnięty błąd diagnostyczny, włącza regulator i ponownie ocenia warunki grzania. Nie oznacza to bezwarunkowego wymuszenia grzania — decyzja zależy od aktualnej temperatury, trybu, okna i pozostałych warunków.

Ręczne przełączenie wyłączonej encji klimatu z powrotem na tryb \`heat\` również potwierdza skasowanie zatrzaśniętego błędu.

## Diagnostyka

Atrybuty głównej encji klimatu zawierają m.in. stan zaworu, stan okna, wskazania użytych encji, status inicjalizacji czujnika zewnętrznego, informację o błędzie oraz dziennik monitorowania. Szczegóły monitorowania i odzyskiwania komunikacji z termostatem opisuje [osobny dokument](docs/aqara-monitoring-recovery.md).

Poziom logowania można ustawić w opcjach każdej instancji: \`ERROR\`, \`WARNING\`, \`INFO\` lub \`DEBUG\`. Domyślnie używany jest poziom \`INFO\`.

## Ważne informacje

- Integracja wymaga encji \`climate\` sterującej fizycznym termostatem oraz dostępnego, numerycznego sensora temperatury.
- Wymagana encja globalnego zapotrzebowania musi należeć do domeny \`binary_sensor\`.
- Czujnik okna i główny przełącznik ogrzewania są opcjonalne.
- Histereza 0,5°C i progi diagnostyczne są obecnie stałymi w kodzie, a nie ustawieniami użytkownika.
- Automatyczne przekazywanie temperatury zewnętrznej wymaga wykrycia przez integrację odpowiedniego zestawu encji urządzenia. Nie jest to bezpośrednie parowanie czujnika z termostatem.
- Po wykryciu błędu ogrzewanie danej instancji zostaje zablokowane do czasu jawnego potwierdzenia (Boost lub ponowne włączenie) albo ponownego uruchomienia/przeładowania wpisu.
- Dokumentacja opisuje zachowanie kodu tej wersji. Przed zastosowaniem w instalacji grzewczej należy przetestować działanie na konkretnym termostacie i sprawdzić bezpieczne zachowanie zaworu.

## Wersja i licencja

Aktualna wersja integracji: **1.0.0**.

Projekt jest udostępniany na licencji GNU General Public License v3.0 — szczegóły w pliku [LICENSE](LICENSE).
