# Do realizacji

## Trend temperatury i wyłączanie grzania przy braku skutecznego ogrzewania

### Cel

Przenieść do integracji Simplify Climate mechanizm wykrywania nieskutecznego ogrzewania, który obecnie jest realizowany przez Node-RED. Integracja ma samodzielnie oceniać, czy pomieszczenie rzeczywiście się ogrzewa, a w przypadku wykrycia problemu wyłączyć grzanie w danym pomieszczeniu.

Trend temperatury będzie wykorzystywany wyłącznie wewnętrznie do diagnostyki. Nie ma być udostępniany jako osobna encja ani atrybut.

### Oczekiwane działanie

1. **Rozpoczęcie grzania**
   - W chwili rozpoczęcia grzania przez termostat integracja rozpoczyna kontrolę skuteczności ogrzewania dla danego pomieszczenia.
   - Zapamiętuje temperaturę początkową oraz początkowy trend temperatury.

2. **Monitorowanie temperatury**
   - Trend jest obliczany na podstawie historii temperatury z ostatnich 10 minut.
   - Zachować dotychczasową semantykę trendu: regresja liniowa, wynik w °C/min.
   - Wartości trendu są aktualizowane w trakcie kontroli; trend nie jest encją udostępnianą w Home Assistant.

3. **Ocena po 30 minutach**
   - Po 30 minutach od rozpoczęcia grzania integracja sprawdza, czy termostat nadal zgłasza aktywne grzanie.
   - Za zauważalny wzrost temperatury uznaje się wzrost o co najmniej 0,1°C względem temperatury początkowej.
   - Jeżeli temperatura wzrosła o co najmniej 0,1°C, kontrola kończy się bez zgłaszania błędu.
   - Jeżeli temperatura nie wzrosła, integracja ocenia trend:
     - trend dodatni albo poprawiający się względem wartości początkowej oznacza, że ogrzewanie nadal może być skuteczne;
     - trend ujemny, który nie poprawił się względem wartości początkowej, oznacza nieskuteczne ogrzewanie.

4. **Reakcja na nieskuteczne ogrzewanie**
   - Integracja ustawia stan błędu ogrzewania dla danego pomieszczenia.
   - Integracja wyłącza grzanie na odpowiednim termostacie.
   - Informacja o błędzie jest udostępniana w Home Assistant jako encja typu `binary_sensor`.
   - Trend pozostaje szczegółem wewnętrznej diagnostyki i nie jest wystawiany na zewnątrz.

5. **Kasowanie błędu**
   - Błąd powinien zostać skasowany po zmianie temperatury zadanej na termostacie lub po ponownym rozpoczęciu grzania, zgodnie z dotychczasowym zachowaniem automatyzacji Node-RED.

### Wymagania techniczne i uwagi

- Nie używać tokenu JWT ani wywołań REST API Home Assistant wymagających ręcznego tokenu.
- Historię temperatury pobierać z mechanizmów dostępnych wewnątrz Home Assistant (Recorder), a bieżące próbki obsługiwać w integracji.
- Po restarcie Home Assistant odtworzyć dostępną historię potrzebną do obliczenia trendu, aby kontrola nie traktowała braku próbek po restarcie jako rzeczywistego trendu zerowego.
- Nie uznawać samego braku wzrostu temperatury za błąd — decyzja musi uwzględniać również trend, zgodnie z powyższymi warunkami.
- Kontrola i stan błędu mają być niezależne dla każdego pomieszczenia/termostatu.
- Mechanizm ma zastąpić odpowiedzialną za tę funkcję logikę Node-RED. Node-RED może w przyszłości reagować na wystawiony przez integrację stan błędu, np. wysyłając powiadomienie, ale nie powinien już samodzielnie diagnozować problemu ani wyłączać termostatu.

### Parametry wynikające z obecnej automatyzacji

| Parametr | Wartość |
|---|---:|
| Okno obliczania trendu | 10 minut |
| Częstotliwość aktualizacji trendu | 10 sekund |
| Czas obserwacji od rozpoczęcia grzania | 30 minut |
| Minimalny wymagany wzrost temperatury | 0,1°C |

## Rozdzielenie temperatury zadanej i temperatury według planu

### Cel

Rozdzielić temperaturę ustawianą bezpośrednio przez użytkownika od temperatury wynikającej z aktywnego planu. Integracja ma udostępniać dwa punkty sterowania typu `climate`:

- **Temperatura zadana** – bieżąca temperatura, według której realizowane jest grzanie. Ręczne zmiany temperatury w pomieszczeniu wpływają na tę encję.
- **Temperatura według planu** – temperatura wynikająca z harmonogramu lub innego aktywnego trybu, np. „poza domem”.

### Oczekiwane działanie

- Scheduler i tryb „poza domem” korzystają z encji temperatury według planu.
- Ręczne kontrolki temperatury w pomieszczeniach korzystają z encji temperatury zadanej.
- Zmiana temperatury w encji „według planu” aktualizuje zarówno wartość planu, jak i temperaturę zadaną.
- Ręczna zmiana temperatury zadanej nie wyłącza ani nie przełącza globalnego trybu „wg planu” lub „poza domem”.
- Jeżeli temperatura zadana w co najmniej jednym pomieszczeniu różni się od temperatury wynikającej z aktywnego trybu, stan realizacji tego trybu powinien sygnalizować odstępstwo (np. kolorem żółtym), zamiast sugerować, że tryb został wyłączony.
- Obie encje korzystają ze wspólnego mechanizmu sterowania ogrzewaniem. Rozdzielenie dotyczy źródła i sposobu zmiany temperatury, a nie dwóch niezależnych regulatorów grzania.

## Uporządkowanie globalnego zapotrzebowania na ciepło

### Cel

Usunąć zależność integracji od konkretnej encji Home Assistant wpisanej na stałe w kodzie i określić jednoznaczny sposób uwzględniania globalnego zapotrzebowania na ciepło.

### Zakres do zaprojektowania i realizacji

- Zastąpić odwołania do konkretnego identyfikatora encji konfigurowalnym źródłem informacji o globalnym zapotrzebowaniu.
- Ustalić, czy Simplify Climate jedynie odczytuje zewnętrzny sygnał zapotrzebowania, czy również agreguje zapotrzebowanie z poszczególnych pomieszczeń i udostępnia wynik jako własną encję.
- Zachować rozdzielenie odpowiedzialności: sterowanie fizycznym piecem nie powinno być automatycznie przenoszone do integracji bez odrębnej decyzji projektowej.
- Ujednolicić sposób korzystania z informacji o globalnym zapotrzebowaniu we wszystkich elementach integracji.

## Uzupełnienie konfiguracji i walidacji

### Cel

Dokończyć istniejący config flow tak, aby konfiguracja integracji była spójna z jej funkcjami i nie pozwalała zapisać niepoprawnych lub niespójnych ustawień.

### Zakres

- Uporządkować pola konfiguracji oraz ich wartości domyślne.
- Naprawić obsługę `initial_temperature`: kod odczytuje tę wartość podczas zapisu, ale pole nie jest obecnie udostępnione w formularzu.
- Dodać walidację wybranych encji i sprawdzanie, czy wskazane encje istnieją oraz mają oczekiwane domeny.
- Zweryfikować zasady unikalności konfiguracji, aby przypadkowo nie tworzyć kilku wpisów sterujących tym samym termostatem.
- Uwzględnić w konfiguracji źródło globalnego zapotrzebowania, zgodnie z docelowym rozwiązaniem opisanym wyżej.

## Likwidacja referencji do lokalnego Home Assistant

### Cel

Usunąć z kodu wszystkie zależności wskazujące na konkretną, prywatną instancję Home Assistant. Integracja ma działać po instalacji w dowolnej instancji HA, bez konieczności ręcznego poprawiania kodu przez użytkownika.

### Zakres

- Usunąć wpisany na stałe adres `192.168.0.181:8123` oraz inne adresy IP, hosty i porty należące do lokalnej instancji.
- Zrezygnować z odpytywania własnego REST API Home Assistant pod adresem instancji, w szczególności z użycia endpointu historii `/api/history/period/`. Zamiast tego korzystać z wewnętrznych mechanizmów Home Assistant, w tym Recorder API, tam gdzie potrzebny jest dostęp do historii.
- Usunąć mechanizm ręcznego uwierzytelniania nagłówkiem `Authorization: Bearer ...` i wszelkie wymagania dotyczące tokenu JWT lub Long-Lived Access Token. Integracja powinna korzystać z uprawnień i API udostępnianych jej przez Home Assistant.
- Usunąć odwołania wpisane na stałe do encji z konkretnej instalacji, w szczególności `binary_sensor.potrzeba_grzania` występujący w `climate.py` i `sensor.py`. Jeżeli dana funkcja wymaga zewnętrznej encji, jej identyfikator musi być wybierany przez użytkownika w konfiguracji integracji i przechowywany w config entry.
- Przejrzeć wszystkie pliki integracji pod kątem innych lokalnych identyfikatorów encji, adresów, nazw hostów, ścieżek i danych uwierzytelniających. Każda zależność od encji zewnętrznej musi wynikać z ustawień użytkownika, a nie z wartości wpisanej na stałe w kodzie.
- Zachować referencje do encji, które użytkownik wskazuje podczas konfiguracji, np. termostatu, czujnika temperatury, kontaktronu okna czy źródła globalnego zapotrzebowania. Samo korzystanie z encji HA jest prawidłowe — niedopuszczalne jest jedynie zakładanie z góry konkretnych identyfikatorów z jednej instalacji.
- Sprawdzić również dokumentację, przykłady konfiguracji i pliki pomocnicze, aby nie zawierały danych pochodzących z prywatnej instancji.
