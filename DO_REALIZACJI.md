# Do realizacji

## Regulacja po osiągnięciu temperatury zadanej (dogrzewanie)

> **Status:** poprawka implementacyjna i dokumentacja przygotowane na branchu `fix/heating-after-target`. Wymaga testów na Home Assistant.

- [x] Rozdzielić stan zgłaszania zapotrzebowania na ciepło (`hvac_action`) od fizycznego stanu zaworu (`valve_open`).
- [x] Po osiągnięciu temperatury zadanej zakończyć zgłaszanie zapotrzebowania, ale pozostawić zawór otwarty (Aqara 30°C).
- [x] Zamykać zawór dopiero przy temperaturze zadanej + histereza i potwierdzonym globalnym zapotrzebowaniu na ciepło.
- [x] Przy wyłączonym lub nieznanym stanie globalnego ogrzewania pozostawiać zawór otwarty, także po przekroczeniu temperatury zadanej + histereza.
- [x] Przy ponownym spadku poniżej temperatury zadanej − histereza wznowić zgłaszanie zapotrzebowania.
- [x] Dostosować watchdog, aby kontrolował fizyczny stan zaworu, a nie wyłącznie `hvac_action`.
- [x] Zaktualizować dokumentację Mechanizmu A/B i opisać scenariusze dogrzewania.
- [ ] Testy na rzeczywistym Home Assistant: osiągnięcie temperatury zadanej, próg histerezy przy globalnym grzaniu on/off/unknown, ponowne zapotrzebowanie i watchdog.

## Monitoring Aqary i diagnostyka reakcji termicznej

> **Status:** poprawki bezpieczeństwa i współbieżności naniesione na branch `feature/aqara-monitoring-recovery`. Szczegółowa, aktualna specyfikacja i plan testów znajdują się w [docs/aqara-monitoring-recovery.md](docs/aqara-monitoring-recovery.md).

- [x] Rozdzielenie niezgodnej wartości zadanej (A) od braku reakcji termicznej (B).
- [x] A: pierwsza komenda i maksymalnie 5 ponowień, tolerancja ±1°C, timeout 5 s.
- [x] A: ponawianie po błędach wywołania usługi; po wyczerpaniu prób błąd, blokada i końcowe 5°C bez weryfikacji.
- [x] B: pomiary trendu w °C/30 min, rzeczywiste znaczniki czasu, pełna precyzja.
- [x] B: jeden restart na cykl, ponowienie pełnej diagnostyki od początku.
- [x] Dwie próby ponowienia niedostępnego odczytu temperatury.
- [x] Serializacja komend Aqary i unieważnianie nieaktualnych operacji.
- [x] Wyłączenie termostatu i otwarcie okna zamykają zawór także bez odczytu temperatury.
- [x] Wspólny próg trendu 0,3°C/30 min pozostaje stałą wewnętrzną, bez pola konfiguracji.
- [x] Poziom logowania per wpis integracji: ERROR, WARNING, INFO, DEBUG; domyślnie INFO.
- [x] Logi diagnostyczne Mechanizmu A/B, komend Aqary, odzyskiwania, błędów i cyklu życia.
- [ ] Testy automatyczne z mockami Home Assistant/Aqary.
- [ ] Testy na rzeczywistym Home Assistant oraz scenariusze restartu, reload i zmiany żądania.

## Inicjalizacja wymaganych czujników po załadowaniu

- [x] Przed rozpoczęciem sterowania wymagać poprawnego, liczbowego odczytu skonfigurowanego czujnika temperatury pomieszczenia.
- [x] Wykonać pierwszą próbę natychmiast, a następnie maksymalnie 10 ponowień co 60 sekund.
- [x] Do czasu zakończenia inicjalizacji nie uruchamiać sterowania zaworem, Mechanizmu A/B ani watchdogu.
- [x] Po sukcesie uruchamiać listenery, opcjonalną konfigurację zewnętrznego pomiaru i normalną pracę.
- [x] Po wyczerpaniu prób zgłaszać blokujący błąd; anulować oczekujące ponowienia przy unload.
- [ ] Testy automatyczne i test po restarcie HA z opóźnionym uruchomieniem czujnika.

## Automatyczna obsługa zewnętrznego pomiaru temperatury zaworu

- [x] Automatycznie wykrywać funkcję na podstawie encji powiązanych z tym samym urządzeniem co skonfigurowany zawór: `select` z opcjami `internal`/`external` oraz `number` `external_temperature_input`.
- [x] Nie wymagać wyboru producenta ani dodatkowych pól konfiguracji; przy braku kompletu encji zachować standardowe sterowanie `climate`.
- [x] Po wykryciu przełączać zawór na pomiar zewnętrzny i wysyłać aktualną temperaturę z już skonfigurowanego czujnika pomieszczenia.
- [x] Aktualizować wejście zewnętrznej temperatury przy zmianach odczytu.
- [x] Przy niedostępności źródłowego czujnika lub błędzie przekazania temperatury zgłaszać błąd i blokować grzanie; nie przełączać automatycznie na czujnik wewnętrzny.
- [x] Ponawiać wykrywanie brakujących encji: 10 razy co minutę, a następnie co godzinę przez 10 godzin; po sukcesie lub unload anulować dalsze próby.
- [ ] Testy automatyczne wykrywania, harmonogramu ponowień i obsługi zewnętrznego pomiaru.
- [ ] Test na rzeczywistym zaworze Zigbee2MQTT i czujniku temperatury.

## Rozdzielenie temperatury zadanej i temperatury według planu

> **Status: implementacja przygotowana na branchu `feature/planned-and-target-temperature`; oczekuje na weryfikację, scalenie i testy na Home Assistant.**

### Cel

Rozdzielić temperaturę ustawianą bezpośrednio przez użytkownika od temperatury wynikającej z aktywnego planu. Integracja ma udostępniać dwa punkty sterowania typu climate:

- **Temperatura zadana** – bieżąca temperatura, według której realizowane jest grzanie. Ręczne zmiany wpływają na tę encję.
- **Temperatura według planu** – temperatura wynikająca z harmonogramu lub innego aktywnego trybu, np. „poza domem”.

### Oczekiwane działanie

- [x] Scheduler i tryb „poza domem” mogą korzystać z encji temperatury według planu.
- [x] Ręczne kontrolki temperatury korzystają z encji temperatury zadanej.
- [x] Zmiana temperatury w encji „według planu” aktualizuje zarówno wartość planu, jak i temperaturę zadaną.
- [x] Każde wywołanie ustawienia temperatury według planu ponownie stosuje ją do temperatury zadanej, również gdy wartość planu jest taka sama jak poprzednio.
- [x] Ręczna zmiana temperatury zadanej nie zmienia temperatury planowanej ani nie przełącza trybu globalnego.
- [ ] Jeżeli temperatura zadana w co najmniej jednym pomieszczeniu różni się od temperatury wynikającej z aktywnego trybu, stan realizacji tego trybu sygnalizuje odstępstwo (np. kolorem żółtym), zamiast sugerować wyłączenie trybu. Wymaga to integracji z logiką globalnego panelu/trybu, poza samymi encjami climate.
- [x] Obie encje korzystają ze wspólnego mechanizmu sterowania ogrzewaniem. Rozdzielenie dotyczy źródła i sposobu zmiany temperatury, a nie dwóch niezależnych regulatorów.
- [x] Zachować dotychczasowy identyfikator encji temperatury zadanej, aby nie zmieniać jej istniejącego entity_id.
- [x] Odtwarzać temperaturę planowaną i zadaną niezależnie po restarcie Home Assistant.

## Uporządkowanie globalnego zapotrzebowania na ciepło

> **Status: implementacja uzupełniona.** Źródło globalnego zapotrzebowania jest wskazywane w konfiguracji każdej instancji Simplify Climate.

### Cel

Usunąć zależność integracji od konkretnej encji Home Assistant wpisanej na stałe w kodzie i określić jednoznaczny sposób uwzględniania globalnego zapotrzebowania na ciepło.

### Przyjęte rozwiązanie

- [x] Wskazywać encję globalnego zapotrzebowania w konfiguracji integracji; akceptowana jest encja z domeny `binary_sensor`.
- [x] Odczytywać zewnętrzny sygnał — Simplify Climate nie agreguje samodzielnie zapotrzebowania z pomieszczeń i nie tworzy własnej encji globalnej.
- [x] Zachować rozdzielenie odpowiedzialności: integracja nie steruje fizycznym piecem.
- [x] Korzystać z tego samego skonfigurowanego źródła w `climate.py` i `sensor.py`.
- [x] Nasłuchiwać zmian wskazanej encji, aby ponownie oceniać stan termostatu bez oczekiwania na zmianę temperatury.
- [x] Udostępnić wybór źródła również w opcjach istniejących wpisów integracji, aby można je było uzupełnić bez usuwania i ponownego dodawania urządzeń.

**Uwaga dotycząca istniejących konfiguracji:** wpisy utworzone przed tą zmianą nie mają zapisanego źródła. Należy wskazać je w opcjach Simplify Climate. Do czasu uzupełnienia pola integracja nie ma informacji o globalnym zapotrzebowaniu.

## Uzupełnienie konfiguracji i walidacji

> **Status: implementacja uzupełniona.** Pola konfiguracji, wartości domyślne i walidacja są uporządkowane.

### Cel

Dokończyć config flow tak, aby konfiguracja była spójna z funkcjami integracji i nie pozwalała zapisać niepoprawnych lub niespójnych ustawień.

### Zakres

- [x] Uporządkować pola konfiguracji oraz ich wartości domyślne.
- [x] Uzupełnić polskie etykiety i opis pól formularza konfiguracji.
- [x] Udostępnić initial_temperature w formularzu i walidować zakres 5–30°C oraz krok 0,5°C.
- [x] Dodać walidację domen i istnienia wybranych encji.
- [x] Dodać kontrolę unikalności konfiguracji dla tego samego termostatu.
- [x] Uwzględnić w konfiguracji źródło globalnego zapotrzebowania jako wybieraną encję `binary_sensor`.

## Likwidacja referencji do lokalnego Home Assistant

> **Status: przegląd zakończony.** W repozytorium nie znaleziono pozostałych odwołań do prywatnej instancji Home Assistant.

### Cel

Usunąć z kodu wszystkie zależności wskazujące na konkretną, prywatną instancję Home Assistant. Integracja ma działać po instalacji w dowolnej instancji HA, bez ręcznego poprawiania kodu.

### Zakres

- [x] W aktualnym kodzie integracji nie znaleziono prywatnego adresu IP, hosta ani portu.
- [x] W aktualnym kodzie nie znaleziono ręcznego uwierzytelniania Authorization: Bearer ani aktywnych wywołań REST API Home Assistant.
- [x] Usunąć nieużywane importy związane z aiohttp i klientem HTTP z sensor.py.
- [x] Usunąć odwołania do konkretnego identyfikatora globalnego zapotrzebowania z `climate.py` i `sensor.py`; źródło wynika z konfiguracji.
- [x] Przejrzeć wszystkie pliki integracji pod kątem innych lokalnych identyfikatorów encji, adresów, nazw hostów, ścieżek i danych uwierzytelniających.
- [x] Zachować referencje do encji wskazywanych przez użytkownika podczas konfiguracji, np. termostatu, czujnika temperatury i kontaktronu okna.
- [x] Sprawdzić dokumentację, przykłady konfiguracji i pliki pomocnicze pod kątem danych pochodzących z prywatnej instancji.

**Wynik przeglądu:** repozytorium zawiera dokument `DO_REALIZACJI.md`, ale nie zawiera osobnego README ani przykładów konfiguracji YAML. W kodzie i dokumentacji nie znaleziono prywatnych adresów IP, nazw hostów, lokalnych ścieżek, danych uwierzytelniających ani stałych identyfikatorów encji globalnego zapotrzebowania. Referencje do encji wybieranych w formularzu pozostają celowe.

## Monitoring i odzyskiwanie reakcji termostatu zewnętrznego (Aqara)

> **Status:** poprawki implementacyjne naniesione na branch `feature/aqara-monitoring-recovery`. Szczegółowa, aktualna specyfikacja, status oraz plan testów znajdują się w [docs/aqara-monitoring-recovery.md](docs/aqara-monitoring-recovery.md).

- [x] Mechanizm A: pierwsza komenda + maksymalnie 5 ponowień, tolerancja ±1°C, timeout 5 s.
- [x] Mechanizm A: ponawianie także po błędach wywołania usługi; po wyczerpaniu prób błąd, blokada i końcowe 5°C bez weryfikacji.
- [x] Mechanizm B: monitoring trendu podczas grzania i po wyłączeniu, z rzeczywistymi znacznikami czasu.
- [x] Mechanizm B: jedna sekwencja odzyskiwania i pełny restart diagnostyki od początku.
- [x] Dwie próby ponowienia odczytu temperatury.
- [x] Serializacja poleceń, unieważnianie starych operacji i sprzątanie zadań przy unload.
- [x] Wyłączenie termostatu i otwarte okno zamykają zawór także przy niedostępnej temperaturze.
- [x] Wspólny próg 0,3°C/30 min pozostaje stałą wewnętrzną, bez pola konfiguracji.
- [ ] Testy automatyczne.
- [ ] Testy na rzeczywistym Home Assistant.

## Oddzielenie logiki regulacji od urządzenia wykonawczego (wirtualne i beztermostatowe pomieszczenia)

> **Status: pomysł zapisany do przyszłej realizacji. Nie rozpoczęto implementacji. Zadanie będzie realizowane osobno, na nowym branchu, po ustaleniu szczegółów architektury.**

### Cel

Umożliwić utworzenie wpisu Simplify Climate dla pomieszczenia, w którym nie ma zewnętrznej encji `climate` (np. schody). Simplify Climate ma samodzielnie obliczać zapotrzebowanie na grzanie i sterować wskazanym wykonawcą, zamiast wymagać fizycznego termostatu Aqara lub innego urządzenia typu climate.

### Założenie architektoniczne

Oddzielić wspólną logikę regulatora od sposobu komunikacji z urządzeniem wykonawczym. Logika regulacji powinna działać niezależnie od tego, czy polecenia są przekazywane do zewnętrznej encji climate, prostego przełącznika, czy też nie ma żadnego wykonawcy.

Rozważyć obsługę trzech wariantów wpisu:

1. **Zewnętrzna encja climate** – dotychczasowy sposób działania, w tym obsługa Aqara i jej diagnostyka. Istniejące konfiguracje muszą zachować dotychczasowe działanie i identyfikatory encji.
2. **Prosty wykonawca przełącznikowy** – wpis bez zewnętrznej encji climate, sterujący wskazaną encją przełącznika, np. `input_boolean`, przez `turn_on` i `turn_off`. Simplify Climate samodzielnie podejmuje decyzję o rozpoczęciu i zakończeniu grzania.
3. **Brak wykonawcy** – opcjonalny wariant monitorujący, w którym integracja oblicza i udostępnia stan regulacji, ale nie steruje urządzeniem.

### Wymagania do zaprojektowania i realizacji

- [ ] Rozdzielić logikę regulacji (temperatura zadana i planowana, histereza, globalne zapotrzebowanie, obsługa okna i stan grzania) od adaptera komunikującego się z wykonawcą.
- [ ] Umożliwić konfigurację pomieszczenia bez zewnętrznej encji `climate`; czujnik temperatury pomieszczenia nadal pozostaje wymaganym źródłem pomiaru.
- [ ] Dodać wybór rodzaju wykonawcy i walidację wymaganych pól zależnie od wybranego wariantu.
- [ ] Dla wykonawcy przełącznikowego sterować wskazaną encją przez włączenie/wyłączenie, z uwzględnieniem dostępności encji i bez zbędnego powtarzania poleceń.
- [ ] Zachować wspólne zasady regulacji dla wszystkich wariantów, tak aby nie powstawały dwa niezależne regulatory temperatury.
- [ ] Ograniczyć diagnostykę specyficzną dla Aqary do wariantu korzystającego z zewnętrznej encji climate; nie uruchamiać jej dla prostego przełącznika ani wariantu bez wykonawcy.
- [ ] Określić, które encje climate, sensory i atrybuty są udostępniane w każdym wariancie oraz zachować spójne znaczenie ich stanów.
- [ ] Zachować kompatybilność wsteczną istniejących wpisów i nie wymagać ich ponownej konfiguracji.
- [ ] Przygotować testy automatyczne dla wszystkich wariantów, w tym restartu, reload, niedostępności czujnika i wykonawcy oraz zmian trybu/temperatury.
- [ ] Opisać konfigurację i różnice między wariantami w dokumentacji.

### Ważne ograniczenie projektowe

Nie wykorzystywać `generic_thermostat` jako pośredniego wykonawcy dla Simplify Climate. Jest on samodzielnym regulatorem z własną nastawą i histerezą, więc połączenie go z drugim regulatorem mogłoby prowadzić do dwóch niezależnych mechanizmów podejmujących decyzję o grzaniu. W wariancie wirtualnym wykonawcą powinien być prosty przełącznik, a decyzje regulacyjne powinny należeć do Simplify Climate.

### Zakres poza bieżącymi pracami

Na obecnym etapie nie zmieniać konfiguracji ani działania istniejących wpisów. Wpis dla schodów nadal może być oznaczany jako niepoprawny, dopóki nie zostanie zaprojektowana i wdrożona obsługa wpisów bez zewnętrznej encji climate.

## Uniezależnienie obsługi zewnętrznej temperatury od producentów i modeli

> **Status:** plan przyszłego rozwoju. Obecny mechanizm wykrywania i obsługi encji pozostaje bez przebudowy.

### Cel

Zapewnić obsługę zewnętrznego pomiaru temperatury w sposób oparty na możliwościach i encjach udostępnianych przez Home Assistant, a nie na nazwie producenta, modelu urządzenia ani szczegółach konkretnej integracji.

### Kierunek prac

- [ ] Zdefiniować neutralny kontrakt funkcjonalny dla urządzenia udostępniającego zewnętrzny pomiar temperatury: wybór źródła pomiaru oraz encja przyjmująca wartość temperatury.
- [ ] Wykrywać obsługiwane możliwości na podstawie domen, atrybutów i relacji encji w rejestrze Home Assistant, bez sprawdzania nazw producentów i modeli.
- [ ] Zweryfikować, czy istniejące encje Home Assistant pozwalają opisać tę funkcję w sposób bardziej ogólny; unikać dodawania konfiguracji specyficznej dla pojedynczych urządzeń.
- [ ] Oddzielić wykrywanie możliwości od ich wykorzystania, tak aby można było w przyszłości dodawać kolejne sposoby udostępniania zewnętrznego pomiaru bez zmian w logice regulacji.
- [ ] Zachować dotychczasowe działanie i kompatybilność istniejących konfiguracji podczas migracji.
- [ ] Przygotować testy dla urządzeń różnych producentów oraz urządzeń, które nie udostępniają zewnętrznego wejścia temperatury.

### Zakres obecnych prac

Na obecnym etapie nie przebudowywać mechanizmu wykrywania ani nie wprowadzać adapterów producentów. Zachować aktualną obsługę jako rozwiązanie przejściowe; przyszłe prace architektoniczne zaplanować i wykonać osobno.
