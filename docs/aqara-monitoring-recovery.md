# Monitoring i odzyskiwanie komunikacji z termostatem zewnętrznym (Aqara)

## Cel i zakres

Dokument zawiera specyfikację oraz status implementacji mechanizmu dla Simplify Climate. Implementacja została naniesiona na branch `feature/aqara-monitoring-recovery`; testy integracyjne na rzeczywistym Home Assistant pozostają do wykonania.

Mechanizm rozróżnia dwa niezależne rodzaje problemów:

1. **Niezgodna wartość zadana:** Aqara nie ma wartości oczekiwanej przez regulator. Reakcją jest ponowienie właściwej komendy.
2. **Brak spodziewanej reakcji mimo poprawnej wartości zadanej:** Aqara pokazuje właściwą wartość, ale nie obserwujemy oczekiwanej reakcji termicznej. Reakcją jest kontrolowana sekwencja przełączenia na przeciwną wartość skrajną, a następnie przywrócenie wartości właściwej.

Nie wolno traktować tych przypadków zamiennie.

## Wartości i źródło prawdy

W obecnym sterowaniu:
- aktywne żądanie grzania / otwarcie zaworu: 30°C;
- brak żądania grzania / zamknięcie zaworu: 5°C.

Są to obecne wartości robocze. Implementacja powinna korzystać ze wspólnych stałych/konfiguracji, a nie powielać wartości w wielu miejscach.

**Stan regulatora Simplify Climate jest źródłem prawdy.** Stan Aqary służy do weryfikacji wykonania polecenia i obserwacji reakcji. Sam odczyt Aqary nie może zmieniać decyzji regulatora.

## Mechanizm A — niezgodna wartość zadana

### Wykrywanie

Po wysłaniu polecenia integracja czeka maksymalnie 5 sekund na aktualizację stanu Aqary, a następnie sprawdza odczytaną wartość zadaną z uwzględnieniem tolerancji ±1°C. Jeśli wartość nadal jest poza akceptowanym zakresem, wykrywa niezgodność.

Należy uwzględnić opóźnienie Zigbee/raportowania, niedostępność encji i krok temperatury urządzenia. Brak odczytu nie może być traktowany jak konkretna, błędna wartość.

### Reakcja

1. Ponowić tę samą, aktualnie oczekiwaną wartość (30°C albo 5°C).
2. Po czasie na dostarczenie i raportowanie ponownie sprawdzić stan.
3. Ograniczyć liczbę prób i częstotliwość ponawiania.
4. Jeśli wartość nadal nie jest zgodna, zgłosić błąd synchronizacji/komunikacji z urządzeniem.

Limit prób i odstępy ponowień są określone w dalszej części dokumentu: maksymalnie 5 ponowień co minutę, łącznie 6 wysłań. Czas oczekiwania na aktualizację stanu po każdej komendzie wynosi maksymalnie 5 sekund.

### Zakazy

- Nie wykonywać sekwencji przeciwnej wartości 5/30°C jako reakcji na samą niezgodność.
- Nie zmieniać wewnętrznego stanu grzania tylko dlatego, że Aqara nie przyjęła polecenia.
- Nie uznawać samego wysłania komendy za potwierdzenie jej wykonania.

## Mechanizm B — poprawna wartość zadana, brak spodziewanej reakcji

### Wykrywanie

Wartość zadana Aqary jest zgodna z oczekiwaniem regulatora, ale monitorowanie temperatury pomieszczenia nie potwierdza spodziewanej reakcji.

Przykłady:
- regulator żąda grzania, Aqara ma 30°C, ale temperatura pomieszczenia nie wykazuje wiarygodnego wzrostu;
- regulator zakończył grzanie, Aqara ma 5°C, ale temperatura pomieszczenia nie wykazuje wiarygodnego spadku w odpowiednim czasie.

Temperatura pomieszczenia reaguje z opóźnieniem. Nie wolno diagnozować awarii na podstawie pojedynczego odczytu ani braku natychmiastowej zmiany. Reakcja termiczna jest pośrednim wskaźnikiem — nie jest bezpośrednim pomiarem położenia zaworu.

### Monitorowanie skuteczności rozpoczętego grzania — uzgodnione założenia

Dotychczasowa logika oceny trendu wymaga zastąpienia. Nowy mechanizm ma oceniać dynamikę wzrostu temperatury według kolejnych przedziałów czasowych od rozpoczęcia grzania.

Wszystkie trendy są wyrażane w tej samej jednostce: °C/30 min. Trend nie wymaga historii próbek ani regresji — oblicza się go z dwóch kolejnych pomiarów temperatury oraz rzeczywistego czasu, jaki upłynął między nimi. Po każdym pomiarze wykorzystywanym do obliczenia trendu zapamiętuje się temperaturę i rzeczywisty czas pomiaru jako punkt odniesienia dla następnego przedziału.

| Czas od rozpoczęcia grzania | Analizowany przedział | Wymagany warunek |
|---|---|---|
| 10 min | 0–10 min | Obliczenie i zapamiętanie trendu początkowego; bez oceny skuteczności |
| 30 min | 10–30 min | Trend musi być większy niż trend z okresu 0–10 min |
| 60 min | Ostatnie 30 min (30–60) | Trend musi osiągnąć co najmniej 50% wartości oczekiwanej |
| 90 min | Ostatnie 30 min (60–90) | Trend musi osiągnąć co najmniej 100% wartości oczekiwanej |
| Każde kolejne 30 min | Ostatnie 30 min | Trend musi osiągnąć co najmniej 100% wartości oczekiwanej |

W kontroli po 30 minutach porównujemy dwa różne przedziały: 10–30 min oraz 0–10 min. Ponieważ pomiar kontrolny następuje w 30. minucie, trend 10–30 jest liczony od temperatury zapamiętanej w 10. minucie, czyli za rzeczywisty czas około 20 minut. Jeśli po tej kontroli oba wymagane warunki są już spełnione — trend 10–30 jest większy od trendu początkowego oraz spełnia próg oczekiwanego trendu — diagnostyka kończy się sukcesem; nie czekamy na pomiary po 60 i 90 minutach. Od kontroli po 60 minutach (jeżeli diagnostyka nadal jest potrzebna) zawsze analizujemy wyłącznie okres od poprzedniego pomiaru kontrolnego (zwykle 30 minut), a nie średni trend od początku grzania.

### Wspólna konfiguracja oczekiwanego trendu

- Oczekiwany trend jest jednym wspólnym parametrem konfiguracji całej integracji, jednakowym dla wszystkich pomieszczeń.
- Proponowana wartość domyślna: **0,3°C/30 min**.
- Próg 50% przy kontroli po 60 minutach oznacza domyślnie **0,15°C/30 min**.
- Od kontroli po 90 minutach wymagane jest pełne **0,3°C/30 min** (lub odpowiednio 100% skonfigurowanej wartości).
- Uczenie się instalacji i automatyczne wyznaczanie wartości oczekiwanego trendu nie wchodzą w zakres obecnych założeń. Mogą zostać rozważone w późniejszym etapie.

Trend temperatury jest wskaźnikiem pośrednim. Nasłonecznienie również może powodować wzrost temperatury; na obecnym etapie akceptujemy to ograniczenie i nie próbujemy rozpoznawać źródła wzrostu.

Niedostępność bieżącej temperatury nie może być interpretowana jako trend zerowy ani jako niespełnienie progu. Jeśli odczyt temperatury jest niemożliwy w zaplanowanym punkcie kontrolnym, tę samą kontrolę należy ponowić po 1 minucie. Jeśli odczyt nadal jest niemożliwy, należy ponowić ją jeszcze raz po kolejnej minucie. Liczba ponowień jest wewnętrznym parametrem integracji, domyślnie **2** (maksymalnie dwie próby ponowienia po pierwszej nieudanej kontroli). Każda taka próba przesuwa dalszy harmonogram diagnostyki o czas opóźnienia — nie należy pomijać kontroli ani traktować braku odczytu jako wartości temperatury. Po wyczerpaniu dwóch ponowień zgłaszany jest błąd i blokowany jest udział termostatu w globalnym zapotrzebowaniu na ciepło. Do obliczenia trendu wystarczą dwa pomiary: temperatura z poprzedniego punktu kontrolnego i temperatura bieżąca, wraz z rzeczywistymi znacznikami czasu.

Powyższe kryteria dotyczą rozpoczęcia i trwania grzania. Dla zakończenia grzania trzeba osobno zaprojektować wiarygodne kryteria. Bezwładność cieplna pomieszczenia oznacza, że temperatura może nie zacząć spadać przez dłuższy czas. Nie należy automatycznie przenosić kryteriów diagnostyki grzania na diagnostykę zatrzymania.

### Reakcja — sekwencja wymuszająca reakcję

Po potwierdzeniu braku spodziewanej reakcji, przy jednocześnie poprawnej wartości zadanej:

1. Ponownie odczytać aktualny stan regulatora i ustalić aktualną wartość oczekiwaną.
2. Wysłać wartość przeciwną:
   - przy oczekiwanym 30°C wysłać 5°C;
   - przy oczekiwanym 5°C wysłać 30°C.
3. Utrzymać przeciwną wartość przez około **5–10 sekund**.
4. Ponownie sprawdzić decyzję regulatora.
5. Jeśli oczekiwanie się nie zmieniło, przywrócić właściwą wartość (30°C albo 5°C). Jeśli się zmieniło, wysłać nową, aktualnie oczekiwaną wartość — nigdy nie przywracać nieaktualnego polecenia.
6. Zweryfikować przyjęcie przywróconej wartości i wznowić obserwację reakcji termicznej.

Czas 5–10 sekund jest wartością początkową wynikającą z doświadczeń użytkownika i powinien być parametrem możliwym do dostrojenia.

## Bezpieczeństwo i współbieżność

Sekwencja odzyskiwania musi być atomowa względem pozostałych poleceń dla danego termostatu:

- maksymalnie jedna sekwencja odzyskiwania na instancję;
- zwykłe polecenia 5°C/30°C nie mogą przeplatać się z sekwencją;
- przed przywróceniem wartości należy ponownie sprawdzić aktualną decyzję regulatora;
- zmiana żądania grzania w trakcie sekwencji nie może doprowadzić do przywrócenia nieaktualnej wartości;
- otwarcie okna, wyłączenie termostatu, zmiana globalnego zapotrzebowania i inne zmiany stanu muszą zostać uwzględnione;
- unload/reload i restart nie mogą pozostawić callbacków, które później wyślą nieaktualne polecenia;
- diagnostyka i odzyskiwanie nie mogą uruchamiać konkurujących operacji.

Implementacja powinna serializować polecenia oraz odrzucać nieaktualne callbacki (np. przez identyfikator/generację operacji lub równoważny mechanizm).

## Wyniki i błędy

Należy rozróżnić co najmniej:
- **niepotwierdzona wartość zadana** — urządzenie nie przyjęło oczekiwanej wartości mimo ponowień;
- **brak reakcji termicznej** — wartość zadana jest poprawna, ale temperatura nie potwierdza oczekiwanej reakcji;
- **odzyskiwanie w toku** — trwa sekwencja przełączenia i przywracania;
- **odzyskiwanie skuteczne** — urządzenie przyjęło przywróconą wartość; obserwacja jest kontynuowana;
- **odzyskiwanie nieskuteczne** — nadal brak potwierdzenia wartości lub reakcji.

Nie należy utożsamiać braku reakcji termicznej z awarią komunikacji Zigbee. Przyczyna może leżeć w mechanice zaworu, baterii, grzejniku, instalacji lub warunkach pomiaru.

Szczegóły reprezentacji stanów w atrybutach climate/binary_sensor, kody błędów, zasady ich kasowania oraz wpływ błędów na dalsze grzanie zostaną ustalone w projekcie implementacji. Błąd nie powinien znikać wyłącznie dlatego, że użytkownik zmienił temperaturę zadaną, jeśli jego przyczyna nadal występuje.

## Odpowiedzialność komponentów

- **Simplify Climate:** monitoring, porównanie wartości, ponawianie poleceń, diagnostyka reakcji termicznej, sekwencja odzyskiwania, anulowanie nieaktualnych operacji i udostępnianie błędów.
- **Home Assistant / automatyzacje:** powiadomienia i prezentacja błędów.
- Integracja nadal nie steruje fizycznym piecem; korzysta z istniejącego zewnętrznego sygnału globalnego zapotrzebowania.
- Node-RED nie powinien równolegle sterować tym samym termostatem ani realizować drugiej kopii diagnostyki.

## Status decyzji i zakresu

- [x] Czas oczekiwania na aktualizację stanu Aqary — maksymalnie 5 sekund.
- [x] Potwierdzanie wartości Aqary z tolerancją ±1°C.
- [x] Obsługa niedostępności temperatury — dwie próby ponowienia co minutę, następnie błąd i blokada grzania.
- [x] Błąd jest udostępniany przez istniejące atrybuty climate oraz encję binary_sensor; osobna encja postępu monitorowania nie jest wymagana w uzgodnionym zakresie.
- [x] Wewnętrzny limit restartów Mechanizmu B wynosi 1; parametr nie jest wystawiony w konfiguracji.
- [x] Błąd jest czyszczony przy uruchomieniu/reload integracji oraz na początku akcji Boost. Zwykła zmiana temperatury lub trybu go nie kasuje.

Nie ma obecnie otwartych decyzji projektowych blokujących dalsze prace. Pozostają testy na Home Assistant oraz ewentualne poprawki wynikające z ich rezultatów.

## Plan testów implementacji

1. Regulator oczekuje 30°C, Aqara ma 5°C — ponowienie 30°C, bez sekwencji resetującej.
2. Regulator oczekuje 5°C, Aqara ma 30°C — ponowienie 5°C, bez sekwencji resetującej.
3. Aqara przyjmuje wartość po ponowieniu — bez trwałego błędu.
4. Aqara nie przyjmuje wartości po wszystkich próbach — odpowiedni błąd.
5. Aqara ma 30°C, ale brak potwierdzonej reakcji grzania — 5°C, 5–10 sekund, następnie aktualna wartość oczekiwana.
6. Aqara ma 5°C, ale brak potwierdzonej reakcji po zatrzymaniu — 30°C, 5–10 sekund, następnie aktualna wartość oczekiwana.
7. Zmiana żądania w trakcie sekwencji — brak przywrócenia nieaktualnej wartości.
8. Równoczesne wyzwalacze — tylko jedna sekwencja odzyskiwania.
9. Unload/reload lub restart podczas oczekiwania — brak późnego, nieaktualnego polecenia.
10. Niedostępny czujnik lub brak próbek — brak fałszywej diagnozy.
11. Powolny wzrost temperatury i wzrost od słońca — trend nie jest automatycznie uznawany za dowód skutecznego grzania.


---

## Uzgodnienia uzupełniające — kolejność A/B, restart diagnostyki i obsługa błędu

Poniższe ustalenia uzupełniają i w razie sprzeczności zastępują wcześniejsze, ogólne lub otwarte założenia w tym dokumencie.

### Kolejność Mechanizmu A i B

Mechanizmy A i B nie mogą działać jednocześnie ani konkurować. Po każdej zmianie oczekiwanej wartości Aqary najpierw działa Mechanizm A:

- Weryfikacja wartości zadanej rozpoczyna się po wysłaniu pierwszej komendy.
- Jeśli wartość jest niezgodna, ponawiana jest dokładnie ta sama, aktualnie oczekiwana komenda (30°C dla żądania grzania albo 5°C dla braku żądania) co 1 minutę.
- Limit wynosi **5 ponowień**, a nie 5 wysłań łącznie. Oznacza to maksymalnie **6 wysłań: pierwszą komendę oraz 5 ponowień**.
- Ponowienia mieszczą się w oknie pierwszych 10 minut od pierwszego wysłania. Po potwierdzeniu właściwej wartości Mechanizm A kończy działanie i dopiero wtedy rozpoczyna się Mechanizm B.
- Jeśli po wykorzystaniu 5 ponowień lub po upływie 10 minut wartość nie zostanie potwierdzona, zgłaszany jest błąd i cały proces monitorowania zostaje przerwany. Mechanizm B nie startuje.
- Mechanizm A nie wykonuje resetu Aqary ani przełączenia na przeciwną wartość. Jego jedynym działaniem naprawczym jest ponowienie tej samej oczekiwanej komendy.

### Mechanizm B podczas grzania — restart pełnej sekwencji

Obowiązują uzgodnione kontrole trendu:
- po 10 min: trend początkowy z przedziału 0–10 min;
- po 30 min: trend z 10–30 min musi być większy niż trend początkowy;
- po 60 min: trend z ostatnich 30 min musi wynosić co najmniej 50% wartości oczekiwanej;
- po 90 min i dalej co 30 min: trend z ostatnich 30 min musi wynosić co najmniej 100% wartości oczekiwanej.

Jeśli Mechanizm B wykryje brak wymaganej reakcji termicznej, mimo że Mechanizm A potwierdził poprawną wartość Aqary, wykonywany jest reset opisany w dalszej części dokumentu. Po przywróceniu i potwierdzeniu oczekiwanej wartości cała diagnostyka grzania zaczyna się od początku: nowe okno 0–10 min, następnie kontrole 10–30, 30–60, 60–90 i kolejne. Nie wolno kontynuować starych okien ani używać trendów sprzed resetu.

Liczba restartów jest ograniczona wewnętrznym parametrem integracji, domyślnie 1. Parametr nie jest obecnie wystawiany w konfiguracji użytkownika; implementacja powinna umożliwiać łatwą zmianę wartości w przyszłości. Po wyczerpaniu limitu restartów i ponownym niespełnieniu kryterium zgłaszany jest błąd.

### Mechanizm B po wyłączeniu grzania

Diagnostyka po zatrzymaniu grzania obejmuje wyłącznie dwie kontrole:

| Czas od wyłączenia grzania | Analizowany przedział | Wymagany warunek |
|---|---|---|
| 10 min | 0–10 min | Obliczenie i zapamiętanie trendu początkowego; bez oceny skuteczności |
| 30 min | 10–30 min | Trend musi być mniejszy niż trend z okresu 0–10 min |

Jeżeli po 30 minutach oba warunki są spełnione — trend z przedziału 10–30 min jest mniejszy od trendu początkowego oraz nie przekracza oczekiwanego trendu grzania (domyślnie 0,3°C/30 min) — diagnostyka kończy się od razu bez błędu. Nie czekamy na kolejne pomiary i nie wykonujemy resetu. Jeżeli trend przekracza próg oczekiwanego trendu grzania, zgłaszany jest błąd. Jeżeli trend nie jest mniejszy od trendu początkowego, ale nie przekracza progu oczekiwanego trendu grzania, nadal obowiązuje zasada: wykonać dozwolony reset, a po wyczerpaniu limitu zakończyć bez błędu. Po przywróceniu i potwierdzeniu oczekiwanej wartości cała sekwencja po wyłączeniu zaczyna się od początku: nowe okno 0–10 min i ponowna kontrola 10–30 min. Nie wolno kontynuować poprzednich okien pomiarowych.

Liczba restartów jest taka sama jak dla diagnostyki grzania i korzysta z tego samego wewnętrznego parametru. Na obecnym etapie przyjmujemy **1 pełną sekwencję resetującą**; parametr pozostaje wewnętrzny, bez pola w konfiguracji użytkownika, i może zostać zmieniony w przyszłości.

Dodatkowa reguła określa, kiedy po wyłączeniu grzania zgłosić błąd:
- jeśli trend po wyłączeniu przekracza wartość oczekiwanego trendu dla grzania (domyślnie 0,3°C/30 min), zgłosić błąd;
- jeśli trend jest równy lub niższy od tej wartości, nie zgłaszać błędu, nawet jeśli nie spełnia warunku spadku względem trendu początkowego.

Także po wyczerpaniu limitu restartów, jeśli trend nie spadł względem pierwszego okna, ale nie przekracza progu oczekiwanego trendu grzania, diagnostyka kończy się bez błędu. Ma to ograniczać fałszywe alarmy związane np. z nasłonecznieniem lub krótkim, około minutowym załączeniem ogrzewania.

### Sekwencja resetująca Aqary

Reset jest używany wyłącznie wtedy, gdy Mechanizm A potwierdził prawidłową wartość zadaną, ale Mechanizm B wykrył brak oczekiwanej reakcji termicznej:

1. Odczytać aktualny stan regulatora i ustalić aktualną wartość oczekiwaną.
2. Wysłać wartość przeciwną (dla oczekiwanego 30°C — 5°C; dla oczekiwanego 5°C — 30°C).
3. Odczekać 5–10 sekund.
4. Ponownie odczytać aktualny stan regulatora.
5. Przywrócić wartość wynikającą z aktualnego stanu regulatora, nie zaś bezwarunkowo wartość zapamiętaną przed resetem.
6. Potwierdzić przyjęcie przywróconej wartości przez Mechanizm A.
7. Dopiero po potwierdzeniu rozpocząć od początku odpowiedni wariant Mechanizmu B.

Jeśli w trakcie resetu zmieni się żądanie grzania, należy przywrócić nową, aktualnie oczekiwaną wartość. Nie wolno wysłać nieaktualnego polecenia.

### Błąd blokuje udział termostatu w globalnym zapotrzebowaniu

Zgłoszenie błędu jest blokadą działania termostatu, a nie tylko informacją diagnostyczną:

- termostat z aktywnym błędem nie może zgłaszać zapotrzebowania na ciepło;
- agregacja globalnego zapotrzebowania na ciepło musi pomijać taki termostat;
- do czasu obsługi błędu przez użytkownika termostat nie może ponownie załączyć pieca;
- błąd pozostaje aktywny i nie może być samoczynnie kasowany przez zwykłą zmianę temperatury, trybu lub kolejne uruchomienie diagnostyki;
- blokada dotyczy wyłącznie termostatu z błędem — pozostałe pomieszczenia nadal mogą zgłaszać zapotrzebowanie.

W praktyce stan błędu musi być uwzględniony w stanie/trybie termostatu tak, aby istniejący mechanizm agregacji globalnego zapotrzebowania nie traktował go jako aktywnego żądania grzania.

### Kasowanie błędu przez użytkownika — akcja Boost

Obecny dashboard ogrzewania sygnalizuje błąd na drugiej ikonie karty termostatu (alert na czerwonym tle). Kliknięcie tej ikony wywołuje skrypt Boost integracji.

Uzgodniona zasada:
- wywołanie Boost zawsze najpierw kasuje aktywny błąd, niezależnie od tego, czy w danym momencie grzanie powinno wystartować;
- dopiero po skasowaniu błędu Boost ocenia warunki rozpoczęcia grzania;
- jeśli termostat już grzeje, temperatura bieżąca jest niedostępna albo temperatura bieżąca jest wyższa od zadanej, Boost może nie uruchomić grzania, ale błąd i tak musi zostać skasowany;
- kasowanie błędu i decyzja o rozpoczęciu grzania są dwiema odrębnymi czynnościami;
- świadome kliknięcie użytkownika jest potwierdzeniem obsługi błędu. Po skasowaniu błędu termostat wraca do normalnego sterowania i ponownie może uczestniczyć w globalnym zapotrzebowaniu.

Implementacja Boost musi więc wywołać czyszczenie błędu przed warunkami, które mogą zakończyć akcję bez uruchomienia grzania.


### Uzupełnienie — rzeczywisty czas pomiarów, próby A i zachowanie po błędzie

Te zasady są nadrzędne wobec wcześniejszych opisów opartych na próbkowaniu cyklicznym. Trend ma być liczony z dwóch pomiarów temperatury, a nie z tablicy próbek.

#### Pomiar trendu z rzeczywistym czasem

- W chwili 0 minut zapamiętać wyłącznie temperaturę i rzeczywisty znacznik czasu. Nie obliczać trendu.
- W chwili 10 minut obliczyć trend od pomiaru początkowego: różnica temperatur podzielona przez rzeczywisty czas między tymi dwoma pomiarami. Wynik przeliczyć na °C/30 min. Następnie zapamiętać bieżącą temperaturę i rzeczywisty czas jako nowy punkt odniesienia.
- W chwili 30 minut obliczyć trend od pomiaru z 10. minuty, a więc za rzeczywisty czas, który upłynął od tego pomiaru (nominalnie około 20 minut). Porównać go z trendem początkowym z okresu 0–10 min. Następnie zapamiętać nową temperaturę i rzeczywisty czas.
- W chwili 60 minut i podczas wszystkich kolejnych kontroli postępować analogicznie: obliczać trend od poprzedniego pomiaru kontrolnego, używając rzeczywistego czasu między pomiarami, a następnie aktualizować punkt odniesienia.
- Po wyłączeniu grzania obowiązuje ta sama metoda: pomiar początkowy w chwili 0, obliczenie i zapamiętanie trendu początkowego w chwili 10, a w chwili 30 obliczenie trendu od pomiaru z 10. minuty i porównanie obu trendów.
- Do wzoru zawsze używać rzeczywistej różnicy znaczników czasu, a nie nominalnego czasu z harmonogramu. Dzięki temu opóźnienie lub kolejkowanie zadań nie zafałszuje szybkości zmian temperatury.
- W przeliczeniu na wspólną jednostkę: trend = (temperatura bieżąca − temperatura poprzednia) × 30 min / rzeczywisty czas między pomiarami.
- Wartość trendu obliczać i porównywać z dokładnością do **5 miejsc po przecinku**. Nie zaokrąglać wcześniej wartości używanej do porównań; zaokrąglenie prezentacyjne nie może wpływać na decyzję diagnostyczną.
- Do obliczenia wystarczą temperatura poprzednia, temperatura bieżąca oraz rzeczywiste czasy ich pomiaru. Nie jest wymagane cykliczne próbkowanie co minutę ani przechowywanie historii próbek.

#### Mechanizm A — częstotliwość prób

- Pierwsza komenda jest wysyłana zgodnie z bieżącym stanem regulatora.
- W przypadku niezgodności wartości zadanej ponawiać tę samą oczekiwaną komendę co 1 minutę.
- Łącznie wykonać maksymalnie 5 prób w oknie pierwszych 10 minut.
- Jeśli po maksymalnie 5 próbach lub upływie 10 minut wartość nadal nie jest potwierdzona, ustawić błąd, zablokować zapotrzebowanie tego termostatu na grzanie i przerwać monitorowanie. Mechanizm B nie może się rozpocząć.

#### Błąd i świadome przywrócenie działania

- Błąd zgłoszony przez Mechanizm A lub B blokuje zapotrzebowanie danego termostatu na grzanie. Termostat z błędem nie może uczestniczyć w agregacji globalnego zapotrzebowania, aż do świadomej obsługi przez użytkownika.
- Po wyczerpaniu limitu restartów Mechanizmu B zgłosić błąd i zablokować zapotrzebowanie na grzanie.
- Błąd nie może być automatycznie kasowany przez zmianę temperatury, trybu, kolejne cykle diagnostyczne ani zwykłe zdarzenia pracy termostatu.
- Akcja Boost zawsze najpierw kasuje błąd, niezależnie od tego, czy w danym momencie powinno rozpocząć się grzanie. Dopiero po skasowaniu błędu sprawdzane są warunki uruchomienia grzania. Brak warunków do startu nie może uniemożliwić skasowania błędu.
- Kasowanie błędu i rozpoczęcie grzania są rozdzielone: po skasowaniu błąd znika, a normalny regulator sam decyduje, czy istnieje zapotrzebowanie na ciepło.
- Przy uruchomieniu (boot) integracji błąd jest zawsze czyszczony, niezależnie od tego, czy aktualny stan i temperatura oznaczają, że grzanie powinno wystartować. Po wyczyszczeniu błędu normalna logika regulatora niezależnie ustala, czy uruchomić grzanie.


### Najnowsze doprecyzowania — limity, brak odczytu i precyzja trendu

Te ustalenia uzupełniają wcześniejszą specyfikację i są nadrzędne wobec sprzecznych, starszych zapisów:

- **Mechanizm A:** pierwsze wysłanie komendy oraz maksymalnie 5 ponowień. Ponowienia co 1 minutę. Łącznie maksymalnie 6 wysłań. Nie wykonuje się resetu ani zmiany na przeciwną wartość — sprawdzamy wyłącznie, czy Aqara skutecznie przyjęła oczekiwaną wartość. Po wyczerpaniu ponowień / limitu czasu zgłaszany jest błąd i Mechanizm B nie startuje.
- **Mechanizm B po wyłączeniu:** jeśli po 30 minutach odczyt trendu spełnia oba warunki (trend 10–30 min jest mniejszy od trendu 0–10 min oraz nie przekracza progu oczekiwanego trendu grzania), diagnostyka kończy się od razu. Nie wykonuje się dodatkowych pomiarów ani resetu.
- **Brak odczytu temperatury:** daną kontrolę ponawiamy po minucie; jeśli odczyt nadal jest niemożliwy, ponawiamy ją jeszcze raz po kolejnej minucie. Liczba ponowień jest wewnętrznym parametrem, domyślnie 2. Opóźnienie przesuwa kolejne punkty diagnostyki o rzeczywisty czas oczekiwania. Po wyczerpaniu tych prób zgłaszany jest błąd i blokowany jest udział termostatu w globalnym zapotrzebowaniu na ciepło.
- **Restart Mechanizmu B:** na obecnym etapie przyjmujemy jeden restart — jedną pełną sekwencję resetującą i ponowne rozpoczęcie diagnostyki od początku. Parametr pozostaje wewnętrzny i może być zmieniony w przyszłości.
- **Precyzja:** obliczenia i porównania trendu wykonujemy z dokładnością do 5 miejsc po przecinku. Nie zaokrąglamy wartości przed porównaniem.


### Uzupełnienie ustaleń — błędy Mechanizmu A/B i ich kasowanie (1 grudnia 2026)

Poniższe decyzje są nadrzędne wobec wcześniejszych zapisów oznaczonych jako otwarte lub wymagające doprecyzowania.

#### Brak dostępności temperatury

- W zaplanowanym punkcie kontrolnym, jeśli nie można odczytać temperatury, ponawiamy tę samą kontrolę po 1 minucie.
- Jeśli drugi odczyt również się nie powiedzie, wykonujemy jeszcze jedną próbę po kolejnej minucie. Są to maksymalnie **2 ponowienia** po pierwszym nieudanym odczycie.
- Jeśli po obu ponowieniach nadal nie ma dostępnej temperatury, zgłaszamy błąd i **blokujemy udział tego termostatu w globalnym zapotrzebowaniu na ciepło**.
- Opóźnienia przesuwają dalszy harmonogram diagnostyki o rzeczywisty czas oczekiwania.

#### Niepowodzenie Mechanizmu A — bezpieczna komenda końcowa

- Mechanizm A nadal wykonuje pierwsze wysłanie oraz maksymalnie 5 ponowień co minutę (łącznie maksymalnie 6 wysłań).
- Po wyczerpaniu prób bez potwierdzenia oczekiwanej wartości zgłaszamy błąd, blokujemy udział termostatu w globalnym zapotrzebowaniu i nie uruchamiamy Mechanizmu B.
- Dodatkowo wysyłamy do Aqary komendę ustawienia **5°C** jako próbę przejścia do bezpiecznego stanu.
- Ta końcowa komenda 5°C jest wysyłana bez dalszego oczekiwania, ponawiania ani weryfikowania, czy Aqara ją przyjęła. Nie zmienia to zgłoszonego błędu ani blokady.

#### Czas potwierdzenia komendy Aqary

- Po wysłaniu komendy oczekujemy maksymalnie **5 sekund** na aktualizację stanu Aqary, zanim uznamy, że wartość nie została jeszcze potwierdzona i podejmiemy kolejne działanie zgodnie z Mechanizmem A.
- Potwierdzenie zwykłej komendy wykorzystuje tolerancję ±1°C. Końcowa, awaryjna komenda 5°C po błędzie Mechanizmu A nie jest weryfikowana.

#### Kasowanie błędu przy uruchomieniu i przeładowaniu

Błąd jest kasowany w obu następujących sytuacjach:

1. Przy uruchomieniu Home Assistanta / starcie integracji (boot).
2. Przy ponownym załadowaniu (reload) wpisu integracji.

Kasowanie błędu w tych sytuacjach jest bezwarunkowe i nie zależy od tego, czy w danej chwili istnieją warunki do rozpoczęcia grzania. Po skasowaniu błędu normalna logika regulatora samodzielnie ocenia aktualny stan, temperaturę i zapotrzebowanie. Ręczne przeładowanie integracji również powoduje więc odblokowanie termostatu.

#### Zaktualizowana lista uzgodnionych decyzji

- [x] Co zrobić po wyczerpaniu dwóch ponowień odczytu temperatury — zgłosić błąd i zablokować grzanie danego termostatu.
- [x] Co zrobić z Aqarą po błędzie Mechanizmu A — wysłać 5°C bez oczekiwania na potwierdzenie i bez weryfikacji skuteczności.
- [x] Czas oczekiwania na aktualizację stanu Aqary po komendzie — maksymalnie 5 sekund.
- [x] Kiedy kasować błąd — zarówno przy starcie integracji, jak i przy jej ponownym załadowaniu.
- [x] Kryterium potwierdzenia wartości zadanej Aqary — tolerancja ±1°C (30°C: 29–31°C; 5°C: 4–6°C).


#### Kryterium potwierdzenia wartości zadanej Aqary

- Komendy wysyłane do Aqary pozostają dokładnie takie jak dotychczas: **30°C** przy żądaniu grzania i **5°C** przy braku żądania.
- Przy weryfikacji przyjęcia komendy dopuszczamy tolerancję **±1°C** względem wartości oczekiwanej:
  - dla 30°C zakres **29–31°C** oznacza potwierdzenie;
  - dla 5°C zakres **4–6°C** oznacza potwierdzenie.
- Na aktualizację stanu po wysłaniu komendy czekamy maksymalnie **5 sekund**.
- Tolerancja dotyczy wyłącznie oceny odczytanej wartości. Nie zmienia wartości komend wysyłanych do urządzenia.

## Status implementacji na branchu

**Kod został zaimplementowany; testy na rzeczywistym Home Assistant nie zostały jeszcze wykonane.**

- [x] Mechanizm A: pierwsza komenda i maksymalnie 5 ponowień; odstęp między wysłaniami około 1 minuty.
- [x] Mechanizm A: potwierdzenie wartości 30°C w zakresie 29–31°C oraz 5°C w zakresie 4–6°C.
- [x] Mechanizm A: po niepowodzeniu błąd, blokada grzania i końcowa komenda 5°C bez weryfikacji.
- [x] Mechanizm B: start dopiero po potwierdzeniu Mechanizmu A.
- [x] Mechanizm B podczas grzania: pomiary 0, 10, 30, 60, 90 minut i dalej co 30 minut; trend liczony z dwóch pomiarów i rzeczywistego czasu.
- [x] Mechanizm B po wyłączeniu: pomiary 0, 10 i 30 minut oraz odrębne kryteria zakończenia/błędu.
- [x] Trend porównywany bez wstępnego zaokrąglania; ewentualna prezentacja/logowanie do 5 miejsc po przecinku.
- [x] Sekwencja odzyskiwania: wartość przeciwna, 7 sekund oczekiwania, ponowny odczyt stanu regulatora, przywrócenie aktualnej wartości i pełna weryfikacja Mechanizmem A.
- [x] Po odzyskaniu cały cykl B rozpoczyna się od nowa; limit wynosi 1 sekwencję.
- [x] Dwie próby ponowienia odczytu temperatury co minutę; po ich wyczerpaniu błąd i blokada.
- [x] Błąd blokuje udział termostatu w globalnym zapotrzebowaniu; bezpieczna komenda 5°C jest wysyłana przy każdym błędzie.
- [x] Błąd jest kasowany przy starcie/reload integracji oraz przed oceną warunków w Boost; nie jest kasowany przez zwykłą zmianę temperatury ani trybu.
- [x] Usunięto poprzednią diagnostykę trendu opartą na historii próbek i próbkowaniu co minutę.
- [x] Watchdog nie wysyła równoległych korekt podczas aktywnej operacji A/B.
- [ ] Testy automatyczne i testy na rzeczywistym Home Assistant.
- [ ] Weryfikacja zachowania przy zmianie żądania, unload/reload i restarcie w trakcie oczekiwania.

