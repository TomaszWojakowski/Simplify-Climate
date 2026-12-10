# Monitoring i odzyskiwanie komunikacji z termostatem Aqara

> Ten dokument opisuje mechanizmy diagnostyczne i odzyskiwania dla ścieżki sterowania termostatem Aqara. Nie należy traktować wartości poleceń ani szczegółów komunikacji jako uniwersalnych dla każdego urządzenia obsługiwanego przez Home Assistant. Ogólną konfigurację integracji opisuje [dokumentacja konfiguracji](configuration.md), a przegląd projektu znajduje się w [README](../README.md).

## Cel i zakres

Mechanizm działa niezależnie dla każdego termostatu Simplify Climate. Rozróżnia dwa problemy:

- **Mechanizm A — synchronizacja wartości zadanej:** Aqara nie ma wartości oczekiwanej przez regulator. Integracja ponawia tę samą komendę.
- **Mechanizm B — reakcja termiczna:** Aqara ma poprawną wartość, ale temperatura pomieszczenia nie wykazuje oczekiwanej reakcji. Integracja może wykonać kontrolowaną sekwencję odzyskiwania.

A i B nie działają jednocześnie. B może rozpocząć się dopiero po potwierdzeniu wartości przez A.

## Wartości i źródło prawdy

- Otwarty zawór: wysyłana do Aqary wartość **30°C**.
- Zamknięty zawór: wysyłana do Aqary wartość **5°C**.
- Wartość Aqary opisuje fizyczny stan zaworu, a nie bezpośrednio zapotrzebowanie pomieszczenia na ciepło.
- Stan zgłaszania zapotrzebowania na ciepło (`hvac_action`) i stan zaworu (`valve_open`) są od siebie niezależne.
- Stan regulatora Simplify Climate jest źródłem prawdy. Stan Aqary służy do potwierdzenia wykonania polecenia.

## Regulacja po osiągnięciu temperatury zadanej

- Gdy pomieszczenie grzeje i osiągnie temperaturę zadaną, przestaje zgłaszać zapotrzebowanie na ciepło (`hvac_action` przechodzi z `heating` do `idle`).
- Samo osiągnięcie temperatury zadanej **nie zamyka zaworu**. Zawór pozostaje otwarty, a Aqara nadal ma wartość 30°C.
- Jest to stan dogrzewania: pomieszczenie nie zgłasza już własnego zapotrzebowania, ale zawór pozostaje otwarty.
- Zawór zostaje zamknięty dopiero po osiągnięciu temperatury zadanej + histereza **i tylko wtedy, gdy globalne ogrzewanie nadal zgłasza zapotrzebowanie** (`global_heating_entity` ma stan `on`).
- Jeśli przy temperaturze zadanej + histereza globalne ogrzewanie nie pracuje albo jego stan jest nieznany, zawór pozostaje otwarty.
- Gdy temperatura spadnie poniżej temperatury zadanej − histereza, pomieszczenie ponownie zgłasza zapotrzebowanie na ciepło.
- Watchdog weryfikuje fizyczny stan zaworu na podstawie `valve_open`, a nie na podstawie samego `hvac_action`.

| Warunek | `hvac_action` | Zawór / Aqara |
|---|---|---|
| Temperatura poniżej zadanej − histereza | `heating` | Otwarty / 30°C |
| Osiągnięcie temperatury zadanej | `idle` | Pozostaje otwarty / 30°C |
| Temperatura co najmniej zadana + histereza, globalne grzanie `on` | `idle` | Zamknięty / 5°C |
| Temperatura co najmniej zadana + histereza, globalne grzanie `off` lub nieznane | `idle` | Pozostaje otwarty / 30°C |
- Potwierdzenie dopuszcza tolerancję **±1°C**: 29–31°C dla komendy 30°C oraz 4–6°C dla komendy 5°C. Wysyłane wartości nie są zaokrąglane ani zmieniane.

## Mechanizm A — weryfikacja wartości zadanej

1. Wysłać wartość wynikającą z aktualnego stanu regulatora.
2. Przez maksymalnie **5 sekund** oczekiwać na raport Aqary.
3. Jeśli wartość nie zostanie potwierdzona, ponowić dokładnie tę samą komendę.
4. Wykonać maksymalnie **5 ponowień** co około minutę — łącznie pierwsza komenda i 5 ponowień, czyli maksymalnie **6 wysłań**.
5. Po potwierdzeniu zakończyć A. Dopiero wtedy, jeśli monitoring jest włączony, rozpocząć B.
6. Po wyczerpaniu prób zgłosić błąd, zablokować grzanie tego termostatu i wysłać do Aqary końcowe **5°C**. Tej awaryjnej komendy nie ponawiać ani nie weryfikować.

Błąd wysłania komendy przez usługę Home Assistant jest traktowany jako nieudane podejście A. Pozostałe podejścia są nadal wykonywane. Dopiero wyczerpanie limitu kończy się błędem.

Mechanizm A nigdy nie wysyła przeciwnej wartości jako metody naprawy. Nie wykonuje resetu Aqary.

## Mechanizm B — monitorowanie reakcji termicznej

### Wspólne zasady

- Oczekiwany trend jest wspólną, wewnętrzną stałą dla wszystkich pomieszczeń: **0,3°C/30 min**.
- Próg nie jest obecnie opcją konfiguracji. Pozostaje jedną wartością w kodzie; nie ma osobnych progów dla pomieszczeń ani wpisów integracji.
- Limit sekwencji odzyskiwania: **1** na cykl diagnostyczny.
- Brak odczytu temperatury w punkcie kontrolnym: ponowić tę samą kontrolę po 1 minucie, maksymalnie **2 razy**. Po wyczerpaniu ponowień zgłosić błąd i zablokować grzanie tego termostatu.
- Opóźnienie ponowienia odczytu przesuwa dalsze punkty diagnostyki. Trend zawsze korzysta z rzeczywistych znaczników czasu.
- Trend = (temperatura bieżąca − poprzednia) × 30 min / rzeczywisty czas między pomiarami. Obliczenia i porównania korzystają z pełnej precyzji; nie zaokrąglać przed porównaniem.

### Podczas grzania

| Czas od startu | Okno pomiarowe | Kryterium |
|---|---|---|
| 0 min | punkt początkowy | Zapisać temperaturę i czas; bez obliczania trendu |
| 10 min | 0–10 min | Obliczyć i zapamiętać trend początkowy; ustawić nowy punkt odniesienia |
| 30 min | 10–30 min | Trend musi być większy od początkowego i osiągnąć co najmniej 0,3°C/30 min |
| 60 min | od pomiaru z 30 min | Co najmniej 50% progu, czyli 0,15°C/30 min |
| 90 min i dalej co 30 min | od poprzedniego pomiaru kontrolnego | Co najmniej 100% progu, czyli 0,3°C/30 min |

Jeżeli po kontroli w 30. minucie oba warunki są spełnione, diagnostyka kończy się sukcesem. Jeżeli nie, kontynuuje się pomiary według tabeli. Dla kontroli po 60 minutach próg 50% obowiązuje do tej kontroli; od 90. minuty obowiązuje pełny próg.

### Po wyłączeniu grzania

| Czas od wyłączenia | Okno pomiarowe | Działanie |
|---|---|---|
| 0 min | punkt początkowy | Zapisać temperaturę i czas |
| 10 min | 0–10 min | Obliczyć trend początkowy i zapisać nowy punkt |
| 30 min | 10–30 min | Porównać trend z trendem początkowym |

Po 30 minutach:

- Jeżeli trend 10–30 jest mniejszy od trendu początkowego **i** nie przekracza 0,3°C/30 min, zakończyć diagnostykę bez błędu i bez resetu.
- Jeżeli trend przekracza 0,3°C/30 min, zgłosić błąd.
- Jeżeli trend nie jest mniejszy od początkowego, ale nie przekracza 0,3°C/30 min, wykonać dozwoloną sekwencję odzyskiwania. Po wyczerpaniu limitu zakończyć bez błędu.

### Sekwencja odzyskiwania

Sekwencja jest dozwolona wyłącznie po potwierdzeniu przez A poprawnej wartości Aqary i wykryciu przez B braku oczekiwanej reakcji:

1. Odczytać aktualny stan regulatora.
2. Wysłać przeciwną wartość (30°C → 5°C albo 5°C → 30°C).
3. Odczekać **7 sekund**.
4. Ponownie odczytać aktualny stan regulatora.
5. Przywrócić wartość wynikającą z aktualnego stanu, a nie zapamiętaną przed resetem.
6. Potwierdzić przywróconą wartość pełnym Mechanizmem A.
7. Po potwierdzeniu rozpocząć cały odpowiedni wariant B od początku — nowe pomiary 0, 10, 30 minut itd. Nie wykorzystywać wcześniejszych okien.

Jeżeli żądanie zmieni się w trakcie sekwencji, przywrócić nową wartość oczekiwaną. Nie wysyłać nieaktualnego polecenia.

## Serializacja i cykl życia

- Wszystkie komendy do Aqary są serializowane blokadą dla danej encji. Nie mogą wykonywać się równolegle ani przeplatać.
- Każda operacja ma identyfikator generacji. Po zmianie żądania stare zadania stają się nieaktualne i nie mogą wysłać kolejnej komendy.
- Wywołanie usługi, które już rozpoczęło się przed zmianą generacji, może dokończyć się; nowsza komenda czeka na zwolnienie blokady i jest wysyłana po nim.
- Przy unload encji zadania są anulowane i oczekuje się na ich zakończenie.
- Watchdog nie koryguje Aqary, gdy trwa operacja A/B lub oczekiwanie na kontrolę B.

## Błędy i blokada grzania

- Błąd A lub B blokuje udział danego termostatu w globalnym zapotrzebowaniu na ciepło. Pozostałe pokoje działają niezależnie.
- Błąd pozostaje aktywny; zwykła zmiana temperatury, trybu lub kolejne zdarzenie nie kasują go.
- Po błędzie integracja ustawia stan termostatu na wyłączony i wysyła Aqara 5°C jako próbę bezpiecznego zamknięcia zaworu. Nie weryfikuje skuteczności tej końcowej komendy.
- Akcja Boost najpierw kasuje błąd, a dopiero później ocenia warunki uruchomienia grzania. Brak warunków do startu nie może uniemożliwić skasowania błędu.
- Uruchomienie Home Assistanta oraz ponowne załadowanie wpisu integracji bezwarunkowo kasują błąd. Normalna logika regulatora później samodzielnie ocenia, czy grzanie powinno wystartować.
- Zwykłe wyłączenie termostatu i otwarcie okna muszą zamykać zawór także wtedy, gdy czujnik temperatury jest niedostępny. Brak temperatury nie może blokować polecenia zamknięcia.

## Inicjalizacja po załadowaniu integracji

Każda encja Simplify Climate przed rozpoczęciem sterowania ogrzewaniem musi zakończyć inicjalizację wymaganego czujnika temperatury pomieszczenia wskazanego w konfiguracji. Pierwsza próba odczytu odbywa się natychmiast po załadowaniu encji. Jeśli stan czujnika jest unknown, unavailable, nie istnieje albo nie daje się sparsować jako liczba, integracja ponawia próbę co 60 sekund, maksymalnie 10 razy (pierwsza próba plus 10 ponowień).

Do czasu udanej inicjalizacji integracja nie podejmuje decyzji o grzaniu, nie wysyła komend sterujących zaworem, nie uruchamia Mechanizmu A/B ani watchdogu. Po uzyskaniu poprawnego odczytu rejestruje listenery, konfiguruje opcjonalny zewnętrzny pomiar zaworu, a następnie rozpoczyna normalną pracę. Wykrywanie opcjonalnych encji Aqary zachowuje własny, niezależny harmonogram ponowień.

Jeśli czujnik nie będzie dostępny po wszystkich 10 ponowieniach, integracja zgłasza blokujący błąd i podejmuje dotychczasową próbę bezpiecznego zamknięcia zaworu. Ponowienia inicjalizacji są anulowane przy usuwaniu/przeładowaniu encji. Po zakończonej inicjalizacji późniejsza utrata czujnika jest obsługiwana przez dotychczasową logikę pracy, a nie przez procedurę startową.

## Automatyczne wykrywanie zewnętrznego czujnika temperatury

Obsługa zewnętrznego pomiaru jest opcjonalnym rozszerzeniem. Nie wymaga wyboru producenta ani dodatkowego pola w konfiguracji wpisu Simplify Climate.

Podczas uruchamiania encji integracja sprawdza encje przypisane w rejestrze Home Assistant do tego samego urządzenia co skonfigurowany fizyczny termostat. Jeśli komplet nie jest jeszcze dostępny (np. Zigbee2MQTT rejestruje encje z opóźnieniem), integracja ponawia samo wykrywanie w tle: najpierw 10 razy co 60 sekund, a następnie raz na godzinę przez kolejne 10 godzin. Pierwsza próba odbywa się od razu podczas uruchamiania encji. Po znalezieniu kompletu integracja konfiguruje pomiar i kończy ponawianie. Po wyczerpaniu wszystkich prób pozostawia standardowe sterowanie `climate`; brak opcjonalnych encji sam w sobie nie blokuje ogrzewania. Ponawianie jest anulowane przy usuwaniu/przeładowaniu encji. Funkcja zostaje aktywowana tylko wtedy, gdy wykryte zostaną oba elementy:

- encja `select` oferująca jednocześnie opcje `internal` i `external`;
- encja `number` o identyfikatorze kończącym się na `_external_temperature_input`.

Jeśli komplet nie zostanie znaleziony albo wykryto niejednoznaczność, integracja nie ingeruje w dodatkowe encje i działa dotychczasowym, standardowym sposobem przez platformę `climate`.

Po wykryciu funkcji integracja:
1. przełącza źródło pomiaru termostatu na `external`;
2. wysyła aktualny odczyt z czujnika temperatury pomieszczenia wskazanego już w konfiguracji Simplify Climate;
3. aktualizuje wartość wejścia zewnętrznego przy każdej zmianie odczytu;
4. nadal steruje zaworem przez standardową encję `climate` i nie zmienia mechanizmów A/B.

Nie jest to bezpośrednie parowanie czujnika z zaworem. Simplify Climate przekazuje odczyt przez encje Home Assistant udostępnione przez integrację urządzenia (np. Zigbee2MQTT).

Jeżeli po wykryciu funkcji źródłowy czujnik stanie się niedostępny albo nie uda się przełączyć trybu/przekazać temperatury, integracja zgłasza błąd i blokuje grzanie w tym pomieszczeniu. Nie przełącza automatycznie termostatu z powrotem na pomiar wewnętrzny. Odblokowanie podlega dotychczasowym zasadom kasowania błędu (Boost lub ponowne uruchomienie/przeładowanie wpisu).

## Diagnostyczne logowanie

Poziom logowania jest ustawiany osobno w opcjach każdego wpisu integracji Simplify Climate. Dostępne poziomy:

- `ERROR` — wyłącznie błędy i blokady ogrzewania.
- `WARNING` — ostrzeżenia oraz błędy.
- `INFO` — podstawowy przebieg pracy, uruchomienie wpisu, wysyłanie komend, potwierdzenia i zakończenie diagnostyki.
- `DEBUG` — szczegóły prób Mechanizmu A, odczytów i znaczników czasu Mechanizmu B, wyliczonych trendów, progów, generacji operacji i sekwencji odzyskiwania.

Domyślny poziom to `INFO`. Poziom dotyczy konkretnego wpisu integracji, więc zmiana ustawień jednego termostatu nie powinna zmieniać szczegółowości logów pozostałych wpisów. Logi są zapisywane w standardowym logu Home Assistant pod loggerem integracji. Zwiększenie szczegółowości do `DEBUG` warto włączyć na czas diagnozowania problemu, a po zebraniu danych wrócić do `INFO`.

## Status implementacji

- [x] A: 6 wysłań maksymalnie, tolerancja ±1°C, timeout 5 s.
- [x] A: ponawianie także po błędzie wywołania usługi.
- [x] A: błąd, blokada i końcowe 5°C bez weryfikacji.
- [x] B: diagnostyka podczas grzania i po wyłączeniu.
- [x] B: pomiary z rzeczywistymi znacznikami czasu i pełną precyzją.
- [x] B: jeden restart diagnostyki i ponowne rozpoczęcie od początku.
- [x] Dwie próby ponowienia odczytu temperatury.
- [x] Serializacja wysyłania komend, generacje operacji i sprzątanie zadań przy unload.
- [x] Wyłączenie/otwarte okno obsługiwane także przy niedostępnej temperaturze.
- [x] Konfigurowalny poziom logowania per wpis integracji: ERROR, WARNING, INFO, DEBUG (domyślnie INFO).
- [x] Logi komend Aqary, prób A, pomiarów/trendów B, odzyskiwania, błędów i cyklu życia encji.
- [ ] Testy automatyczne z mockami Home Assistant i Aqary.
- [ ] Testy integracyjne na rzeczywistym Home Assistant, w tym restart/reload i zmiana żądania podczas operacji.

## Plan testów

1. A: Aqara ma 5°C, regulator oczekuje 30°C — ponowienia 30°C, bez przeciwnej wartości.
2. A: Aqara ma 30°C, regulator oczekuje 5°C — ponowienia 5°C.
3. A: usługa ustawiania temperatury zgłasza wyjątek w jednym podejściu, ale kolejne podejście działa.
4. A: po sześciu nieudanych wysłaniach błąd, blokada i jedna końcowa komenda 5°C bez weryfikacji.
5. A: odczyt 29°C dla komendy 30°C i 4°C dla komendy 5°C jest akceptowany.
6. B: potwierdzenie A jest wymagane przed startem B.
7. B: poprawne warunki po 30 minutach kończą diagnostykę; niespełnione prowadzą do dalszych kontroli.
8. B: po 60 minutach próg 50%, od 90 minut próg 100%.
9. B po wyłączeniu: oba warunki kończą diagnostykę bez błędu; trend ponad 0,3°C/30 min zgłasza błąd.
10. B: brak odczytu — dwie próby co minutę, a następnie błąd.
11. Odzyskiwanie: zmiana żądania podczas 7-sekundowego impulsu przywraca aktualną wartość.
12. Równoległe zdarzenia: komendy są serializowane i nie dochodzi do przeplatania.
13. Zmiana żądania podczas wysyłania: stara operacja nie wysyła kolejnych komend, a nowsza wykonuje się po zwolnieniu blokady.
14. Wyłączenie termostatu lub otwarcie okna przy niedostępnej temperaturze wysyła 5°C.
15. Unload/reload podczas oczekiwania: brak późnych komend ze starych zadań.
