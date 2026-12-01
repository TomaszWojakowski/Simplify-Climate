# Do realizacji

## Trend temperatury i wyłączanie grzania przy braku skutecznego ogrzewania

> **Status: implementacja uzupełniona.** Diagnostyka, obsługa warunków brzegowych i encja błędu są zaimplementowane; pozostaje sprawdzenie działania na rzeczywistej instalacji Home Assistant.

### Cel

Przenieść do integracji Simplify Climate mechanizm wykrywania nieskutecznego ogrzewania, wcześniej realizowany przez Node-RED. Integracja samodzielnie ocenia, czy pomieszczenie się ogrzewa, i w razie wykrycia problemu wyłącza grzanie.

Trend temperatury jest wykorzystywany wyłącznie wewnętrznie. Nie jest udostępniany jako osobna encja ani atrybut.

### Oczekiwane działanie

1. **Rozpoczęcie grzania — zrobione**
   - Przy rozpoczęciu grzania uruchamiana jest kontrola dla danej instancji termostatu.
   - Zapamiętywana jest temperatura początkowa.
   - Osobny timer po 10 minutach oblicza trend początkowy.

2. **Monitorowanie temperatury — zrobione**
   - Trend jest obliczany z próbek z ostatnich 10 minut.
   - Zamiast Recordera i regresji liniowej zastosowano różnicę temperatury między pierwszą i ostatnią próbką podzieloną przez czas, w °C/min.
   - Próbki są przechowywane w pamięci konkretnej instancji termostatu; dopisywane są przy zmianie temperatury oraz cyklicznie co minutę podczas diagnostyki.
   - Trend nie jest wystawiany w Home Assistant.
   - Brak wystarczających próbek nie kończy diagnostyki: kontrola jest ponawiana, a brakujący trend początkowy jest uzupełniany przy pierwszej dostępnej okazji.

3. **Ocena po 30 minutach — zrobione**
   - Pierwsza kontrola następuje po 30 minutach, kolejne co 30 minut, jeśli diagnostyka jest kontynuowana.
   - Sprawdzane jest, czy termostat nadal zgłasza aktywne grzanie.
   - Przy braku wzrostu oceniany jest trend: dodatni lub poprawiający się oznacza kontynuację obserwacji, a ujemny niepoprawiający się względem początkowego oznacza nieskuteczne ogrzewanie.
   - Wzrost temperatury o co najmniej 0,1°C kończy kontrolę bez błędu.
   - Płaski trend (0) zachowuje oryginalną logikę Node-RED: jeżeli nie spełnia żadnej z dwóch gałęzi decyzyjnych, bieżąca diagnostyka kończy się bez błędu i bez kolejnego timera. To zachowanie jest świadomie zachowane; nie jest traktowane jako brakująca obsługa.

4. **Reakcja na nieskuteczne ogrzewanie — zrobione**
   - Integracja ustawia wewnętrzny stan błędu i wyłącza grzanie danego termostatu.
   - Błąd jest obecnie dostępny jako atrybuty encji climate (error, error_message).
   - Błąd jest udostępniony również jako osobna encja binary_sensor z klasą problemu; atrybut error_message zawiera opis błędu.
   - **Opcjonalnie poza integracją:** skonfigurować Node-RED do wysyłania powiadomienia na podstawie stanu błędu.

5. **Kasowanie błędu — zrobione w podstawowym zakresie**
   - Błąd jest kasowany po zmianie temperatury zadanej.
   - Błąd jest kasowany po ponownym włączeniu trybu grzania termostatu.

### Wymagania techniczne i uwagi

- [x] Bez tokenu JWT i ręcznego REST API Home Assistant.
- [x] Bez Recordera i NumPy w mechanizmie trendu w climate.py.
- [x] Kontrola i stan błędu są niezależne dla każdej instancji termostatu.
- [x] Trend nie jest wystawiany jako osobna encja ani atrybut.
- [x] Obsłużyć brakujące próbki przez cykliczne próbkowanie i ponawianie kontroli.
- [x] Ujednolicić próg wzrostu temperatury z wymaganiem „co najmniej 0,1°C”.
- [x] Zachować oryginalne zachowanie płaskiego trendu z Node-RED.
- [x] Udostępnić błąd jako binary_sensor.
- [x] Przenieść diagnozowanie i wyłączanie grzania do integracji. Node-RED może jedynie odbierać stan błędu i wysyłać powiadomienia.

**Restart Home Assistant:** próbki są przechowywane w pamięci instancji i nie są odtwarzane po restarcie. Trend musi zostać zebrany ponownie; do tego czasu diagnostyka ponawia kontrolę i nie traktuje braku historii jako trendu zerowego ani samodzielnej podstawy do zgłoszenia błędu. Stan zgłoszonego błędu jest przywracany z atrybutów encji climate i widoczny również w binary_sensor.

### Parametry mechanizmu

| Parametr | Wartość / sposób działania |
|---|---|
| Okno obliczania trendu | 10 minut |
| Trend początkowy | osobny timer po 10 minutach |
| Pierwsza kontrola skuteczności | 30 minut od rozpoczęcia grzania |
| Kolejne kontrole | co 30 minut, gdy kontrola jest kontynuowana |
| Zbieranie próbek | przy zmianie temperatury oraz co minutę podczas diagnostyki |
| Minimalny wymagany wzrost | 0,1°C |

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

> **Status: implementacja naniesiona na branchu `feature/aqara-monitoring-recovery`; oczekuje na testy automatyczne i weryfikację na rzeczywistym Home Assistant.**

Szczegółowy opis działania, warunków wykrywania, reakcji, zabezpieczeń współbieżności i statusu implementacji znajduje się w [`docs/aqara-monitoring-recovery.md`](docs/aqara-monitoring-recovery.md).

### Założenia nadrzędne

- Rozróżnić niezgodną wartość zadaną Aqary od braku reakcji termicznej mimo poprawnej wartości.
- Przy niezgodnej wartości zadanej ponawiać tę samą, aktualnie oczekiwaną komendę — bez sekwencji resetującej.
- Przy potwierdzonym braku reakcji termicznej, mimo prawidłowej wartości zadanej, wykonać sekwencję przeciwną wartością skrajną przez około 5–10 sekund, a następnie przywrócić wartość wynikającą z aktualnego stanu regulatora.
- Zabezpieczyć sekwencję przed równoległymi poleceniami i zmianą stanu w trakcie jej wykonywania.
- Dla monitorowania rozpoczętego grzania przyjąć etapową ocenę trendu: po 10 min zapamiętać trend 0–10 min; po 30 min porównać trend 10–30 min z początkowym; po 60 min wymagać co najmniej 50% wartości oczekiwanej; od 90 min i dalej wymagać 100% wartości oczekiwanej, każdorazowo oceniając ostatnie 30 min.
- Oczekiwana wartość trendu jest jednym wspólnym ustawieniem integracji dla wszystkich pomieszczeń; proponowana wartość domyślna to 0,3°C/30 min. Automatyczne uczenie się tej wartości pozostaje poza obecnym zakresem.
- Decyzje projektowe zostały uzgodnione. Pozostały testy automatyczne i weryfikacja na Home Assistant.


### Dodatkowe uzgodnienia — monitoring Aqary i obsługa błędów

Poniższe punkty uzupełniają wcześniejsze podsumowanie specyfikacji. Szczegółowa treść znajduje się w pliku docs/aqara-monitoring-recovery.md.

- Mechanizm A ma pierwszeństwo przed B: maksymalnie 5 prób w pierwszych 10 minutach. Przy niezgodnej wartości ponawiana jest ta sama oczekiwana komenda. Dopiero potwierdzenie wartości kończy A i pozwala uruchomić B. Niepowodzenie A oznacza błąd i przerwanie całego monitorowania; B nie startuje.
- Podczas grzania Mechanizm B ocenia trend po 10, 30, 60, 90 minutach i dalej co 30 minut. Po wykryciu braku reakcji resetuje Aqarę, a po potwierdzeniu wartości rozpoczyna całą sekwencję pomiarową od początku.
- Po wyłączeniu grzania Mechanizm B wykonuje wyłącznie kontrole po 10 i 30 minutach. Po niespełnieniu warunku spadku trendu resetuje Aqarę i rozpoczyna całą parę kontroli od początku.
- Liczba restartów B jest wspólnym wewnętrznym parametrem dla grzania i wyłączenia, domyślnie 1; nie jest wystawiona w konfiguracji użytkownika.
- Po wyłączeniu grzania błąd jest zgłaszany wyłącznie wtedy, gdy trend przekracza oczekiwany trend grzania (domyślnie 0,3°C/30 min). Trend równy lub niższy od progu nie powoduje błędu, nawet jeśli nie spadł względem pierwszego okna.
- Aktywny błąd blokuje udział danego termostatu w globalnym zapotrzebowaniu na ciepło do czasu ręcznej obsługi. Pozostałe termostaty działają niezależnie.
- Dashboard sygnalizuje błąd na drugiej ikonie karty termostatu; jej akcja wywołuje Boost. Boost zawsze najpierw kasuje błąd, a dopiero później sprawdza, czy powinien rozpocząć grzanie. Brak warunków do startu grzania nie może uniemożliwić skasowania błędu.
- Stara implementacja monitoringu opisana wyżej w tym pliku jest stanem istniejącym i wymaga zastąpienia zgodnie z aktualną specyfikacją. Nie należy traktować dawnych kryteriów płaskiego/ujemnego trendu jako obowiązujących dla nowego mechanizmu.


#### Doprecyzowanie przed implementacją

- Mechanizm A: po niezgodności wartości Aqary ponawia tę samą oczekiwaną komendę co 1 minutę, maksymalnie 5 prób w pierwszych 10 minutach. Niepowodzenie oznacza błąd, zablokowanie zapotrzebowania danego termostatu i przerwanie monitorowania; Mechanizm B nie startuje.
- Trend jest obliczany wyłącznie z temperatury poprzedniego i bieżącego pomiaru oraz rzeczywistego czasu między nimi. Nie potrzeba historii próbek ani cyklicznego próbkowania. W chwili 0 zapamiętywana jest tylko temperatura; w 10. minucie obliczany i zapamiętywany jest trend początkowy; w 30. minucie trend liczony jest od pomiaru z 10. minuty (nominalnie 20 minut); w 60. minucie i kolejnych kontrolach — od poprzedniego pomiaru kontrolnego. Każdy wynik przelicza się na °C/30 min z użyciem rzeczywistego czasu między pomiarami.
- Ta sama metoda dwóch pomiarów i rzeczywistego czasu obowiązuje po wyłączeniu grzania: pomiar początkowy w 0. minucie, trend początkowy w 10. minucie, porównanie trendu 10–30 z trendem 0–10 w 30. minucie.
- Po wyczerpaniu limitu restartów Mechanizmu B zgłaszany jest błąd i blokowane jest zapotrzebowanie danego termostatu na grzanie.
- Błąd blokuje udział termostatu w globalnym zapotrzebowaniu i nie znika samoczynnie. Jest kasowany świadomie przez użytkownika akcją Boost; Boost kasuje błąd zawsze przed oceną warunków uruchomienia grzania.
- Przy każdym uruchomieniu integracji (boot) błąd jest zawsze czyszczony, niezależnie od tego, czy grzanie powinno wystartować. Decyzja o uruchomieniu grzania następuje później, według normalnej logiki regulatora.
- Implementacja trendu nie powinna wykorzystywać poprzedniego rozwiązania opartego na próbkach i cyklicznym próbkowaniu co minutę; należy je zastąpić zapamiętywaniem ostatniej temperatury i rzeczywistego czasu jej pomiaru.


#### Ostatnie doprecyzowania specyfikacji

- Mechanizm A: pierwsze wysłanie komendy oraz maksymalnie **5 ponowień co 1 minutę** — łącznie maksymalnie 6 wysłań. Nie wykonuje resetu ani przełączenia na przeciwną wartość; wyłącznie weryfikuje przyjęcie oczekiwanej wartości przez Aqarę. Po niepowodzeniu zgłasza błąd i nie uruchamia B.
- Mechanizm B po wyłączeniu: jeżeli po 30 minutach trend 10–30 min jest mniejszy od trendu 0–10 min i nie przekracza oczekiwanego trendu grzania, diagnostyka kończy się od razu bez kolejnych pomiarów i bez resetu.
- Brak odczytu temperatury: daną kontrolę ponawiamy po minucie, maksymalnie **2 razy** (parametr wewnętrzny, domyślnie 2). Po wyczerpaniu ponowień zgłaszamy błąd i blokujemy grzanie. Każde opóźnienie przesuwa dalszą diagnostykę o rzeczywisty czas.
- Limit restartów B: obecnie **1 pełna sekwencja resetująca** na cykl diagnostyczny. Parametr jest wewnętrzny i może być zmieniony w przyszłości.
- Trend jest obliczany z pełną precyzją i porównywany bez wcześniejszego zaokrąglania; wartości prezentowane w logach mogą być formatowane do **5 miejsc po przecinku**.
- Po kontroli grzania w 30. minucie, jeśli oba wymagane warunki są spełnione (trend 10–30 większy od trendu 0–10 oraz spełnia oczekiwany próg), diagnostyka kończy się sukcesem bez oczekiwania na kontrolę po 60 minutach.


#### Uzupełnienie uzgodnień — błędy, bezpieczna wartość i kasowanie

- Po pierwszym nieudanym odczycie temperatury kontrolę ponawiamy po 1 minucie, maksymalnie 2 razy. Jeśli nadal nie można odczytać temperatury, zgłaszamy błąd i blokujemy udział danego termostatu w globalnym zapotrzebowaniu na ciepło.
- Po wyczerpaniu prób Mechanizmu A zgłaszamy błąd i blokujemy termostat; Mechanizm B nie startuje. Dodatkowo wysyłamy do Aqary 5°C, ale tej końcowej komendy nie weryfikujemy i nie ponawiamy.
- Na aktualizację stanu Aqary po zwykłej komendzie czekamy maksymalnie 5 sekund.
- Błąd kasujemy bezwarunkowo zarówno przy uruchomieniu Home Assistanta / starcie integracji, jak i przy ponownym załadowaniu wpisu integracji. Normalna logika regulatora później samodzielnie decyduje, czy grzanie ma wystartować.
- Potwierdzenie wartości Aqary: tolerancja **±1°C** (30°C: 29–31°C; 5°C: 4–6°C).


- Kryterium potwierdzenia wartości Aqary: tolerancja **±1°C**. Dla komendy 30°C akceptujemy odczyt 29–31°C, a dla komendy 5°C — 4–6°C. Wysyłane wartości pozostają dokładnie 30°C i 5°C; na aktualizację stanu czekamy maksymalnie 5 sekund.

 
### Status realizacji — branch `feature/aqara-monitoring-recovery`

- [x] Mechanizm A — wysłanie właściwej komendy i maksymalnie 5 ponowień, z odstępem około minuty.
- [x] Mechanizm A — potwierdzenie wartości z tolerancją ±1°C i czasem oczekiwania do 5 sekund.
- [x] Niepowodzenie A — błąd, blokada grzania i końcowa komenda 5°C bez weryfikacji.
- [x] Mechanizm B — diagnostyka trendu podczas grzania oraz po jego wyłączeniu, z użyciem dwóch pomiarów i rzeczywistych znaczników czasu.
- [x] Trend liczony z pełną precyzją i porównywany bez wstępnego zaokrąglania; prezentacja/logowanie może używać 5 miejsc po przecinku.
- [x] Sekwencja odzyskiwania Aqary, ponowne odczytanie stanu regulatora i weryfikacja przywróconej wartości przez Mechanizm A.
- [x] Jeden wewnętrzny restart na cykl diagnostyczny.
- [x] Dwie próby ponowienia odczytu temperatury; po ich wyczerpaniu błąd i blokada grzania.
- [x] Błąd blokuje udział termostatu w globalnym zapotrzebowaniu; bezpieczna wartość 5°C jest wysyłana przy błędzie.
- [x] Kasowanie błędu przy starcie/reload integracji oraz na początku Boost; brak automatycznego kasowania przy zwykłej zmianie temperatury lub trybu.
- [x] Usunięcie starego mechanizmu próbkowania temperatury co minutę.
- [x] Ochrona przed równoległymi operacjami i nieaktualnymi callbackami przez identyfikator generacji.
- [ ] Testy automatyczne i testy na rzeczywistym Home Assistant.
- [ ] Weryfikacja scenariuszy zmiany żądania, restartu i unload/reload podczas aktywnego monitorowania.
