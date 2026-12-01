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

### Powiązanie z istniejącą diagnostyką ogrzewania

Dla rozpoczęcia grzania należy uwzględnić istniejącą diagnostykę opisaną w DO_REALIZACJI.md:
- próbki temperatury i trend z okna 10 minut;
- pierwsza ocena po 30 minutach, kolejne co 30 minut, jeśli diagnostyka jest kontynuowana;
- wzrost o co najmniej 0,1°C kończy kontrolę jako skuteczną;
- trend dodatni lub poprawiający się może uzasadniać dalszą obserwację;
- brak próbek nie może być interpretowany jako trend zerowy.

Przed implementacją trzeba przejrzeć obecną logikę, w szczególności zachowanie płaskiego trendu oraz wpływ nasłonecznienia. Dodatni trend nie może automatycznie dowodzić, że temperatura rośnie dzięki grzejnikowi.

Dla zakończenia grzania trzeba osobno zaprojektować wiarygodne kryteria. Bezwładność cieplna pomieszczenia oznacza, że temperatura może nie zacząć spadać przez dłuższy czas. Nie należy automatycznie przenosić kryteriów diagnostyki grzania na diagnostykę zatrzymania.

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
