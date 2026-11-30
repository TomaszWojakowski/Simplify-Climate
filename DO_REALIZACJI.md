# Do realizacji

## Trend temperatury i wyłączanie grzania przy braku skutecznego ogrzewania

> **Status: częściowo zrealizowane.** Podstawowy mechanizm działa w integracji, ale pozostały poprawki warunków brzegowych i dokończenie udostępniania błędu.

### Cel

Przenieść do integracji Simplify Climate mechanizm wykrywania nieskutecznego ogrzewania, wcześniej realizowany przez Node-RED. Integracja samodzielnie ocenia, czy pomieszczenie się ogrzewa, i w razie wykrycia problemu wyłącza grzanie.

Trend temperatury jest wykorzystywany wyłącznie wewnętrznie. Nie jest udostępniany jako osobna encja ani atrybut.

### Oczekiwane działanie

1. **Rozpoczęcie grzania — zrobione**
   - Przy rozpoczęciu grzania uruchamiana jest kontrola dla danej instancji termostatu.
   - Zapamiętywana jest temperatura początkowa.
   - Osobny timer po 10 minutach oblicza trend początkowy.

2. **Monitorowanie temperatury — częściowo zrobione**
   - Trend jest obliczany z próbek z ostatnich 10 minut.
   - Zamiast Recordera i regresji liniowej zastosowano różnicę temperatury między pierwszą i ostatnią próbką podzieloną przez czas, w °C/min.
   - Próbki są przechowywane w pamięci konkretnej instancji termostatu; dopisywane są przy zmianie temperatury oraz cyklicznie co minutę podczas diagnostyki.
   - Trend nie jest wystawiany w Home Assistant.
   - Brak wystarczających próbek nie kończy diagnostyki: kontrola jest ponawiana, a brakujący trend początkowy jest uzupełniany przy pierwszej dostępnej okazji.

3. **Ocena po 30 minutach — częściowo zrobione**
   - Pierwsza kontrola następuje po 30 minutach, kolejne co 30 minut, jeśli diagnostyka jest kontynuowana.
   - Sprawdzane jest, czy termostat nadal zgłasza aktywne grzanie.
   - Wzrost temperatury o co najmniej 0,1°C powinien kończyć kontrolę bez błędu.
   - Przy braku wzrostu oceniany jest trend: dodatni lub poprawiający się oznacza kontynuację obserwacji, a ujemny niepoprawiający się względem początkowego oznacza nieskuteczne ogrzewanie.
   - Wzrost temperatury o co najmniej 0,1°C kończy kontrolę bez błędu.
   - Płaski trend (0) zachowuje oryginalną logikę Node-RED: jeżeli nie spełnia żadnej z dwóch gałęzi decyzyjnych, bieżąca diagnostyka kończy się bez błędu i bez kolejnego timera. To zachowanie jest świadomie zachowane; nie jest traktowane jako brakująca obsługa.

4. **Reakcja na nieskuteczne ogrzewanie — częściowo zrobione**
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

> **Status: do realizacji.** Założenia projektowe zostały uzgodnione, ale nie ma jeszcze implementacji dwóch encji climate.

### Cel

Rozdzielić temperaturę ustawianą bezpośrednio przez użytkownika od temperatury wynikającej z aktywnego planu. Integracja ma udostępniać dwa punkty sterowania typu climate:

- **Temperatura zadana** – bieżąca temperatura, według której realizowane jest grzanie. Ręczne zmiany wpływają na tę encję.
- **Temperatura według planu** – temperatura wynikająca z harmonogramu lub innego aktywnego trybu, np. „poza domem”.

### Oczekiwane działanie

- Scheduler i tryb „poza domem” korzystają z encji temperatury według planu.
- Ręczne kontrolki temperatury korzystają z encji temperatury zadanej.
- Zmiana temperatury w encji „według planu” aktualizuje zarówno wartość planu, jak i temperaturę zadaną.
- Ręczna zmiana temperatury zadanej nie wyłącza ani nie przełącza globalnego trybu „wg planu” lub „poza domem”.
- Jeżeli temperatura zadana w co najmniej jednym pomieszczeniu różni się od temperatury wynikającej z aktywnego trybu, stan realizacji tego trybu sygnalizuje odstępstwo (np. kolorem żółtym), zamiast sugerować wyłączenie trybu.
- Obie encje korzystają ze wspólnego mechanizmu sterowania ogrzewaniem. Rozdzielenie dotyczy źródła i sposobu zmiany temperatury, a nie dwóch niezależnych regulatorów.

## Uporządkowanie globalnego zapotrzebowania na ciepło

> **Status: do realizacji.** W kodzie nadal występuje bezpośrednie odwołanie do binary_sensor.potrzeba_grzania.

### Cel

Usunąć zależność integracji od konkretnej encji Home Assistant wpisanej na stałe w kodzie i określić jednoznaczny sposób uwzględniania globalnego zapotrzebowania na ciepło.

### Zakres do zaprojektowania i realizacji

- [ ] Zastąpić odwołania do konkretnego identyfikatora encji konfigurowalnym źródłem globalnego zapotrzebowania.
- [ ] Ustalić, czy Simplify Climate jedynie odczytuje zewnętrzny sygnał zapotrzebowania, czy również agreguje zapotrzebowanie z pomieszczeń i udostępnia wynik jako własną encję.
- [ ] Zachować rozdzielenie odpowiedzialności: sterowanie fizycznym piecem nie powinno być automatycznie przenoszone do integracji bez odrębnej decyzji projektowej.
- [ ] Ujednolicić sposób korzystania z informacji o globalnym zapotrzebowaniu we wszystkich elementach integracji.

## Uzupełnienie konfiguracji i walidacji

> **Status: częściowo zrealizowane.** Pole initial_temperature, walidacja podstawowych encji oraz ochrona przed ponowną konfiguracją tego samego termostatu są już zaimplementowane.

### Cel

Dokończyć config flow tak, aby konfiguracja była spójna z funkcjami integracji i nie pozwalała zapisać niepoprawnych lub niespójnych ustawień.

### Zakres

- [ ] Dokończyć porządkowanie pól konfiguracji oraz ich wartości domyślnych.
- [x] Udostępnić initial_temperature w formularzu i walidować zakres 5–30°C oraz krok 0,5°C.
- [x] Dodać walidację domen i istnienia wybranych encji.
- [x] Dodać kontrolę unikalności konfiguracji dla tego samego termostatu.
- [ ] Uwzględnić w konfiguracji źródło globalnego zapotrzebowania, zgodnie z docelowym rozwiązaniem opisanym wyżej.

## Likwidacja referencji do lokalnego Home Assistant

> **Status: częściowo zrealizowane.** W aktualnym kodzie nie znaleziono prywatnego adresu IP, ręcznego tokenu ani aktywnych wywołań REST API. Nadal występuje zakodowana na stałe encja globalnego zapotrzebowania.

### Cel

Usunąć z kodu wszystkie zależności wskazujące na konkretną, prywatną instancję Home Assistant. Integracja ma działać po instalacji w dowolnej instancji HA, bez ręcznego poprawiania kodu.

### Zakres

- [x] W aktualnym kodzie integracji nie znaleziono prywatnego adresu IP, hosta ani portu.
- [x] W aktualnym kodzie nie znaleziono ręcznego uwierzytelniania Authorization: Bearer ani aktywnych wywołań REST API Home Assistant.
- [x] Usunąć nieużywane importy związane z aiohttp i klientem HTTP z sensor.py.
- [ ] Usunąć odwołania do binary_sensor.potrzeba_grzania z climate.py i sensor.py. Identyfikator zewnętrznej encji musi wynikać z konfiguracji, a nie być wpisany na stałe.
- [ ] Przejrzeć wszystkie pliki integracji pod kątem innych lokalnych identyfikatorów encji, adresów, nazw hostów, ścieżek i danych uwierzytelniających.
- [x] Zachować referencje do encji wskazywanych przez użytkownika podczas konfiguracji, np. termostatu, czujnika temperatury i kontaktronu okna.
- [ ] Sprawdzić dokumentację, przykłady konfiguracji i pliki pomocnicze pod kątem danych pochodzących z prywatnej instancji.
