# Monitoring i odzyskiwanie komunikacji z termostatem zewnętrznym (Aqara)

## Cel i zakres

Dokument opisuje projekt mechanizmu dla Simplify Climate. Na tym etapie jest to wyłącznie specyfikacja — implementacja nastąpi w osobnym kroku.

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

Po wysłaniu polecenia integracja sprawdza wartość zadaną zewnętrznego termostatu. Jeśli po czasie tolerancji nadal różni się od wartości oczekiwanej, wykrywa niezgodność.

Należy uwzględnić opóźnienie Zigbee/raportowania, niedostępność encji i krok temperatury urządzenia. Brak odczytu nie może być traktowany jak konkretna, błędna wartość.

### Reakcja

1. Ponowić tę samą, aktualnie oczekiwaną wartość (30°C albo 5°C).
2. Po czasie na dostarczenie i raportowanie ponownie sprawdzić stan.
3. Ograniczyć liczbę prób i częstotliwość ponawiania.
4. Jeśli wartość nadal nie jest zgodna, zgłosić błąd synchronizacji/komunikacji z urządzeniem.

Liczba prób, odstępy i czas tolerancji pozostają do ustalenia przed implementacją.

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

Wszystkie trendy są wyrażane w tej samej jednostce: °C/30 min. Trend dla danego przedziału jest obliczany na podstawie próbek temperatury z tego przedziału.

| Czas od rozpoczęcia grzania | Analizowany przedział | Wymagany warunek |
|---|---|---|
| 10 min | 0–10 min | Obliczenie i zapamiętanie trendu początkowego; bez oceny skuteczności |
| 30 min | 10–30 min | Trend musi być większy niż trend z okresu 0–10 min |
| 60 min | Ostatnie 30 min (30–60) | Trend musi osiągnąć co najmniej 50% wartości oczekiwanej |
| 90 min | Ostatnie 30 min (60–90) | Trend musi osiągnąć co najmniej 100% wartości oczekiwanej |
| Każde kolejne 30 min | Ostatnie 30 min | Trend musi osiągnąć co najmniej 100% wartości oczekiwanej |

W kontroli po 30 minutach porównujemy dwa różne przedziały: 10–30 min oraz 0–10 min. Od kontroli po 60 minutach zawsze analizujemy wyłącznie ostatnie 30 minut, a nie średni trend od początku grzania.

### Wspólna konfiguracja oczekiwanego trendu

- Oczekiwany trend jest jednym wspólnym parametrem konfiguracji całej integracji, jednakowym dla wszystkich pomieszczeń.
- Proponowana wartość domyślna: **0,3°C/30 min**.
- Próg 50% przy kontroli po 60 minutach oznacza domyślnie **0,15°C/30 min**.
- Od kontroli po 90 minutach wymagane jest pełne **0,3°C/30 min** (lub odpowiednio 100% skonfigurowanej wartości).
- Uczenie się instalacji i automatyczne wyznaczanie wartości oczekiwanego trendu nie wchodzą w zakres obecnych założeń. Mogą zostać rozważone w późniejszym etapie.

Trend temperatury jest wskaźnikiem pośrednim. Nasłonecznienie również może powodować wzrost temperatury; na obecnym etapie akceptujemy to ograniczenie i nie próbujemy rozpoznawać źródła wzrostu.

Brak wystarczających próbek lub niedostępność czujnika nie może być interpretowana jako trend zerowy ani jako niespełnienie progu. W takim przypadku kontrolę należy odroczyć i ponowić po zebraniu wystarczających danych.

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

## Otwarte decyzje przed implementacją

- [ ] Czas tolerancji po wysłaniu polecenia przed wykryciem niezgodności wartości.
- [ ] Liczba ponowień i odstępy dla Mechanizmu A.
- [ ] Dokładne kryteria braku reakcji termicznej przy rozpoczęciu grzania.
- [ ] Osobne kryteria reakcji po zatrzymaniu grzania.
- [ ] Liczba ponownych sekwencji odzyskiwania i odstępy między nimi.
- [ ] Kiedy błąd blokuje dalsze grzanie, a kiedy regulator może kontynuować pracę.
- [ ] Sposób prezentacji postępu i wyniku odzyskiwania w encjach diagnostycznych.
- [ ] Przegląd obecnej diagnostyki ogrzewania, w tym wpływu słońca i płaskiego trendu.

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

- Weryfikacja wartości zadanej odbywa się w pierwszych 10 minutach od wysłania polecenia.
- W tym oknie można wykonać maksymalnie 5 prób.
- Przy niezgodnej wartości ponawiana jest ta sama, właściwa komenda (30°C dla żądania grzania albo 5°C dla braku żądania). Nie wykonuje się sekwencji przeciwnej wartości.
- Po potwierdzeniu właściwej wartości Mechanizm A kończy działanie i dopiero wtedy rozpoczyna się Mechanizm B.
- Jeśli po maksymalnie 5 próbach lub upływie 10 minut wartość nie zostanie potwierdzona, zgłaszany jest błąd i cały proces monitorowania zostaje przerwany. Mechanizm B nie startuje.
- Dokładne odstępy między próbami pozostają do ustalenia w implementacji.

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

Jeżeli po 30 minutach trend z przedziału 10–30 min nie jest mniejszy od trendu początkowego, wykonywany jest reset Aqary. Po przywróceniu i potwierdzeniu oczekiwanej wartości cała sekwencja po wyłączeniu zaczyna się od początku: nowe okno 0–10 min i ponowna kontrola 10–30 min. Nie wolno kontynuować poprzednich okien pomiarowych.

Liczba restartów jest taka sama jak dla diagnostyki grzania i korzysta z tego samego wewnętrznego parametru (domyślnie 1, bez pola w konfiguracji użytkownika).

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
