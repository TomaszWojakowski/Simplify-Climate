# Projekt modyfikacji diagnostyki ogrzewania

**Status:** propozycja do weryfikacji – bez implementacji  
**Repozytorium:** `TomaszWojakowski/Simplify-Climate`  
**Branch bazowy:** `develop`

## 1. Cel i zakres

Celem zmian jest dostosowanie diagnostyki reakcji termostatu do bezwładności cieplnej instalacji oraz dodanie ograniczonego, automatycznego ponawiania po istniejącym błędzie krytycznym.

Projekt obejmuje:
- zmianę zachowania diagnostyki po wyłączeniu grzania;
- dodanie cyklicznych prób ponownego zamknięcia zaworu podczas tej diagnostyki;
- dodanie maksymalnie trzech cykli automatycznego odzyskiwania po istniejącym błędzie krytycznym.

**Diagnostyka reakcji na włączenie grzania pozostaje bez zmian.** Nie zmieniamy jej warunków uruchomienia, pomiarów, progów, sposobu wykrywania błędu ani reakcji termostatu. Jedyną zmianą dotyczącą tej ścieżki jest dodanie mechanizmu automatycznego ponawiania po wystąpieniu błędu krytycznego.

Na tym etapie dokumentuje się wyłącznie projekt. Nie należy wprowadzać zmian w kodzie, konfiguracji ani istniejących plikach integracji.

## 2. Ustalone parametry

| Parametr | Wartość |
|---|---:|
| Domyślny próg zmniejszenia trendu względem trendu odniesienia | **0,1°C / 30 min** |
| Strefa trendu uznawanego za zerowy | **od −0,2 do +0,2°C / 30 min** |
| Interwał ponownej próby zamknięcia zaworu | **30 minut** |
| Czas do automatycznego skasowania błędu krytycznego i kolejnego cyklu odzyskiwania | **2 godziny** |
| Maksymalna liczba cykli odzyskiwania | **3** |
| Pomiary wykorzystywane do analizy trendu | Obecny mechanizm pomiarów 0/10/30 min |

Próg zmniejszenia trendu musi być parametrem integracji konfigurowanym **osobno dla każdego termostatu**. Wartość domyślna dla nowych i nieposiadających własnej wartości konfiguracji termostatów wynosi **0,1°C/30 min**.

Strefa trendu zerowego jest na tym etapie wspólną, stałą wartością dla wszystkich termostatów: od **−0,2 do +0,2°C/30 min**. Nie dodawać dla niej osobnego parametru konfiguracyjnego.

Interwały 30 minut i 2 godziny oraz limit trzech cykli są ustalonymi wartościami projektu.

## 3. Diagnostyka po wyłączeniu grzania

### 3.1. Rozpoczęcie diagnostyki

- Zachować obecny warunek rozpoczęcia diagnostyki: rozpoczyna się ona dopiero po potwierdzeniu przez Aqarę przyjęcia nastawy oznaczającej zamknięcie zaworu (obecnie np. 5°C).
- Nie rozpoczynać jej wyłącznie na podstawie wysłania polecenia do urządzenia.
- Nie zmieniać obecnego mechanizmu potwierdzania wykonania polecenia przez Aqarę.

Potwierdzenie zamknięcia zaworu jest punktem odniesienia dla rozpoczęcia obserwacji reakcji termicznej.

### 3.2. Analiza trendu temperatury

Podstawą oceny jest zmiana trendu temperatury, a nie wymaganie, aby temperatura bezwzględnie zaczęła spadać.

- Wykorzystać obecny mechanizm pomiarów i analizy w punktach 0/10/30 minut.
- Ustalić trend odniesienia na początku monitorowania i zachować go przez cały cykl diagnostyczny. Nie przesuwać punktu odniesienia przy kolejnych pomiarach i nie porównywać wyłącznie z poprzednim pomiarem.
- Ponieważ pojedynczy pomiar w chwili 0 nie pozwala wyznaczyć trendu, trend odniesienia wyznaczyć z pierwszego dostępnego przedziału pomiarowego po rozpoczęciu monitorowania (domyślnie 0–10 min). Kolejne trendy obliczać w tych samych jednostkach, jako zmianę temperatury przeliczoną na 30 minut.
- Diagnostykę uznać za zakończoną prawidłowo, gdy spełniony jest **co najmniej jeden** z dwóch warunków:
  1. aktualny trend jest mniejszy od trendu odniesienia o wartość równą lub większą od skonfigurowanego progu;
  2. aktualny trend znajduje się w strefie trendu zerowego, czyli od **−0,2 do +0,2°C/30 min** (włącznie).
- Próg zmniejszenia trendu jest wyrażony jako zmiana trendu w przeliczeniu na 30 minut. Domyślnie wymagane zmniejszenie wynosi 0,1°C/30 min.
- Strefa zerowa jest wspólna dla wszystkich termostatów i nie jest osobnym parametrem konfiguracyjnym.
- Po spełnieniu któregokolwiek z powyższych warunków zakończyć diagnostykę jako prawidłową.

Przykład: trend odniesienia wynosi +0,6°C/30 min, a późniejszy +0,5°C/30 min. Zmniejszenie o 0,1°C/30 min spełnia domyślne kryterium, mimo że temperatura nadal rośnie. Niezależnie od tego, trend +0,1°C/30 min spełnia kryterium strefy zerowej.

Szczegóły obliczania trendu powinny bazować na istniejącym kodzie i pomiarach. Przed implementacją należy sprawdzić, jak obecnie wyznaczane są wartości trendu, aby nowy próg był porównywany w spójnych jednostkach i przedziałach czasu.

### 3.3. Dalsze działanie diagnostyki

Jeżeli nie jest spełniony żaden z dwóch warunków prawidłowego zakończenia (zmniejszenie względem trendu odniesienia ani osiągnięcie strefy zerowej):
- diagnostyka pozostaje aktywna;
- **nie zgłasza się błędu** i nie ustawia dodatkowego stanu błędu;
- termostat nie jest blokowany z powodu samego braku reakcji termicznej po wyłączeniu;
- diagnostyka trwa do uzyskania wymaganej zmiany trendu albo do ponownego otwarcia zaworu wskutek zapotrzebowania na ciepło.

Ponowne otwarcie zaworu kończy bieżącą diagnostykę wyłączenia. Normalne sterowanie termostatem ma pierwszeństwo przed działaniami diagnostycznymi.

### 3.4. Ponawianie zamknięcia zaworu

Jeżeli diagnostyka nadal trwa i zawór nie został ponownie otwarty z powodu zapotrzebowania:
- co 30 minut wykonać próbę ponownego zamknięcia zaworu;
- próba polega na otwarciu, a następnie ponownym zamknięciu zaworu;
- wykorzystać istniejący mechanizm resetu Aqary, o ile jego obecna implementacja zapewnia wymagane działanie;
- po potwierdzeniu ponownego zamknięcia kontynuować diagnostykę trendu.

Należy zapewnić, że cykliczny reset nie koliduje z normalnym sterowaniem, aktualną operacją Aqary ani nowym zapotrzebowaniem na ciepło. Nieaktualne timery i operacje muszą być unieważniane z wykorzystaniem istniejącego mechanizmu generacji/anulowania operacji.

### 3.5. Stan fioletowy

Stan fioletowy oznacza otwarty zawór przy braku globalnego zapotrzebowania na ciepło.

Nie tworzyć dla niego osobnej diagnostyki ani osobnego rodzaju błędu. Stosować ten sam mechanizm obserwacji trendu. Uwzględnia on bezwładność instalacji: grzejnik może jeszcze oddawać zgromadzone ciepło, mimo że globalne zapotrzebowanie już zanikło.

## 4. Diagnostyka reakcji na włączenie grzania

Obecna diagnostyka reakcji na włączenie grzania pozostaje **bez zmian**.

W szczególności nie zmieniać:
- warunków rozpoczęcia monitorowania;
- sposobu weryfikacji wykonania polecenia przez Aqarę;
- obecnej analizy temperatury i progów;
- warunków wykrycia braku odpowiedniej reakcji;
- sposobu zgłoszenia obecnego błędu krytycznego;
- obecnej reakcji termostatu na ten błąd.

Nie wprowadzać nowej klasyfikacji błędów ani dwóch niezależnych rodzajów błędów. Błąd krytyczny pozostaje tym samym błędem, który integracja zgłasza obecnie przy braku odpowiedniej reakcji na włączenie grzania.

## 5. Automatyczne odzyskiwanie po błędzie krytycznym

Dodać mechanizm automatycznego ponawiania po wystąpieniu obecnego błędu krytycznego.

### 5.1. Zasada działania

- Po wykryciu błędu zachować obecne zachowanie termostatu: błąd jest aktywny, termostat nie zgłasza zapotrzebowania na ciepło i nie uczestniczy w globalnym zapotrzebowaniu.
- Po upływie 2 godzin, jeśli nie wykorzystano jeszcze limitu trzech cykli odzyskiwania, automatycznie skasować błąd.
- Skasowanie błędu po 2 godzinach nie może zależeć od aktualnego zapotrzebowania na ciepło.
- Zapamiętać numer cyklu odzyskiwania, również wtedy, gdy w chwili kasowania błędu pomieszczenie nie potrzebuje grzania.
- Jeżeli temperatura wskazuje zapotrzebowanie, po skasowaniu błędu termostat podejmuje normalną próbę grzania. Reakcja jest sprawdzana przez niezmienioną diagnostykę włączenia.
- Jeżeli pomieszczenie nie potrzebuje grzania, skasować błąd, zapamiętać numer cyklu i nie wymuszać uruchomienia ogrzewania. Gdy zapotrzebowanie pojawi się później, termostat może pracować normalnie.
- Jeżeli podczas kolejnej próby ponownie zostanie wykryty błąd krytyczny, rozpocząć następny cykl oczekiwania 2 godzin.

**Ważne:** brak zapotrzebowania na ciepło po 2 godzinach nie może wstrzymać skasowania błędu ani spowodować, że nagrzanie pomieszczenia będzie warunkiem wykonania resetu. Licznik cykli musi być zachowany także w takim przypadku.

### 5.2. Limit prób

Maksymalnie dopuszczalne są trzy cykle automatycznego odzyskiwania. Po wykorzystaniu limitu nie podejmować kolejnych automatycznych prób i pozostawić istniejący błąd krytyczny do ręcznej interwencji.

Licznik cykli nie musi być odporny na restart Home Assistanta. Nie ma wymagania zapisywania go trwale w konfiguracji lub na dysku; po restarcie HA może zostać wyzerowany.

### 5.3. Rozróżnienie skasowania błędu i rozpoczęcia grzania

Skasowanie błędu oraz rozpoczęcie grzania są odrębnymi czynnościami:
- błąd kasujemy po upływie 2 godzin, jeżeli nie wyczerpano limitu;
- grzanie uruchamia się wyłącznie wtedy, gdy aktualne warunki termostatu wskazują zapotrzebowanie;
- nie wolno wymuszać grzania tylko po to, aby wykonać próbę odzyskiwania.

## 6. Błędy i globalne zapotrzebowanie

Nie wprowadzać nowych rodzajów błędów.

- Brak oczekiwanej reakcji termicznej po wyłączeniu grzania nie jest zgłaszany jako błąd.
- Obecny błąd krytyczny pozostaje związany z diagnostyką reakcji na włączenie grzania.
- Termostat z aktywnym błędem krytycznym nadal nie zgłasza zapotrzebowania na ciepło.
- Globalny czujnik zapotrzebowania nadal uwzględnia pozostałe termostaty zgodnie z obecną logiką.

Nie zmieniać logiki globalnego `binary_sensor.potrzeba_grzania` ani sposobu, w jaki termostat z błędem krytycznym zostaje wyłączony z globalnego zapotrzebowania.

## 7. Wskazówki dotyczące implementacji

Przed zmianami w kodzie przeanalizować istniejące funkcje i wykorzystać je tam, gdzie to możliwe, w szczególności:
- `_async_fail_monitor()`;
- `_start_thermal_monitor()`;
- `_async_verify_aqara()`;
- `_start_aqara_operation()`;
- `_cancel_heating_check()`;
- istniejący mechanizm resetu Aqary;
- mechanizm generacji operacji, który unieważnia nieaktualne timery i zadania.

Wymagania:
- nie tworzyć równoległego mechanizmu resetu Aqary, jeśli obecny można bezpiecznie wykorzystać;
- nie dopuścić do równoczesnego wykonywania sprzecznych operacji Aqary;
- anulować lub unieważniać timery po ponownym otwarciu zaworu, zmianie trybu i innych zdarzeniach kończących bieżącą diagnostykę;
- zachować dotychczasowe zachowanie diagnostyki włączenia;
- dodać próg trendu do parametrów integracji osobno dla każdego termostatu, z domyślną wartością 0,1°C/30 min;
- licznik cykli odzyskiwania może być przechowywany wyłącznie w pamięci i nie musi przetrwać restartu HA.


## 9. Diagnostyka i weryfikacja działania przez MCP

Celem jest umożliwienie późniejszej analizy rzeczywistego działania integracji na podstawie danych dostępnych przez połączenie MCP z Home Assistantem. MCP ma pomagać w odczycie stanu i odtworzeniu przebiegu zdarzeń, ale nie zastępuje testów automatycznych ani pełnej historii Recorder.

### 9.1. Atrybut debug – bieżący stan diagnostyki

Rozszerzyć istniejące informacje debug o spójny zestaw danych pozwalający określić, co termostat aktualnie robi i dlaczego. Nie tworzyć nieograniczonej listy zdarzeń w atrybutach encji.

W miarę możliwości snapshot debug powinien zawierać:

- wersję integracji;
- aktualną fazę diagnostyki, np. `idle`, `heating_check`, `cooling_monitor`, `valve_reset`, `critical_error_recovery`;
- powód rozpoczęcia bieżącej operacji;
- czas rozpoczęcia i identyfikator operacji/generacji;
- ostatnią zakończoną operację i jej wynik;
- temperaturę początkową, trend odniesienia, aktualny trend i czas pomiaru;
- skonfigurowany próg zmniejszenia trendu oraz stałą strefę zerową;
- informację, który warunek zakończenia diagnostyki został spełniony albo dlaczego jest ona kontynuowana;
- ostatnią komendę wysłaną do Aqary, oczekiwaną nastawę, wynik i czas potwierdzenia;
- informację o stanie i terminie kolejnej próby resetu zaworu;
- licznik cykli automatycznego odzyskiwania, limit oraz termin kolejnej próby;
- ostatnią decyzję diagnostyczną i jej uzasadnienie.

Nazwy pól i wartości faz powinny być stabilne i jednoznaczne, aby można je było analizować automatycznie. Wartości liczbowe powinny mieć jawne jednostki albo być opisane nazwami pól wskazującymi jednostkę.

Snapshot ma przedstawiać stan aktualny, a po zakończeniu operacji zachowywać krótkie podsumowanie ostatniej zakończonej operacji. Nie przechowywać w nim pełnej, rosnącej historii zdarzeń.

### 9.2. Logi zdarzeń

Dodać uporządkowane logowanie istotnych zdarzeń diagnostycznych. Logi powinny umożliwiać odtworzenie kolejności działań i decyzji bez konieczności polegania na historii zmian atrybutów encji.

Przykładowe zdarzenia:

- rozpoczęcie i zakończenie monitorowania;
- wysłanie polecenia do Aqary;
- potwierdzenie lub brak potwierdzenia polecenia;
- wykonanie pomiaru temperatury;
- obliczenie trendu odniesienia i kolejnych trendów;
- decyzja o kontynuowaniu lub prawidłowym zakończeniu diagnostyki wraz z powodem;
- rozpoczęcie, wynik i niepowodzenie resetu zaworu;
- przerwanie diagnostyki z powodu nowego zapotrzebowania lub normalnego sterowania;
- wykrycie błędu krytycznego;
- zaplanowanie, wykonanie i wynik automatycznej próby odzyskiwania;
- wyczerpanie limitu automatycznych prób.

Każdy wpis dotyczący operacji powinien, zależnie od dostępności, zawierać:

- znacznik czasu;
- stabilną nazwę zdarzenia;
- identyfikator encji/termostatu;
- identyfikator operacji i numer generacji, aby można było odróżnić aktualne operacje od anulowanych lub nieaktualnych timerów;
- fazę diagnostyki;
- istotne wartości wejściowe i wynik decyzji;
- krótki, jednoznaczny powód decyzji.

Nie logować cyklicznie każdej sekundy ani danych niezwiązanych z diagnostyką. Logi mają być wystarczająco szczegółowe do analizy, ale nie mogą generować nadmiernej liczby wpisów.

### 9.3. Poziomy logowania

- **INFO** – istotne przejścia stanów, rozpoczęcie i zakończenie operacji, wysłanie i potwierdzenie poleceń, wykrycie błędu, decyzje o odzyskiwaniu oraz wynik prób.
- **DEBUG** – szczegółowe próbki temperatury, obliczenia trendów, wartości progów i dodatkowe informacje potrzebne do analizy algorytmu.

Najważniejsze zdarzenia muszą być dostępne na poziomie INFO, aby diagnostyka nie wymagała stałego włączania globalnego DEBUG. Szczegółowe dane pomiarowe i obliczeniowe mogą pozostać na poziomie DEBUG.

Logowanie powinno używać loggera integracji, tak aby można je było filtrować po `simplify_climate`. Nie zapisywać tokenów, haseł ani innych danych uwierzytelniających.

### 9.4. Ograniczenia i sposób analizy przez MCP

Przez MCP można odczytać bieżące stany i atrybuty encji oraz dostępne logi Home Assistanta, w tym wpisy INFO i DEBUG z określonego przedziału czasu. Dostępne statystyki historii nie są równoważne pełnej historii zmian wszystkich encji.

Dlatego:
- bieżący snapshot debug służy do sprawdzenia aktualnej fazy i parametrów;
- logi integracji służą do odtworzenia kolejności zdarzeń w dostępnym okresie;
- historia/statystyki HA mogą być materiałem uzupełniającym, jeśli dana encja je udostępnia;
- brak wpisu w logach nie może być automatycznie traktowany jako dowód, że zdarzenie nie wystąpiło, jeżeli logowanie lub retencja nie zapewniają takiej gwarancji.

W dokumentacji integracji należy opisać, jakie encje i filtry logów należy odczytać podczas analizy problemu oraz jakie ograniczenia ma taka analiza.

### 9.5. Kryteria akceptacji diagnostyki

- Z bieżących atrybutów debug można ustalić fazę, parametry i ostatnią decyzję diagnostyczną.
- Z logów można odtworzyć kolejność kluczowych działań dla pojedynczej operacji.
- Identyfikator operacji/generacji pozwala rozpoznać anulowane lub nieaktualne timery.
- Wpisy INFO wystarczają do odtworzenia głównych przejść i wyników bez włączania DEBUG.
- Wpisy DEBUG pozwalają przeanalizować próbki temperatury i obliczenia trendu.
- Logowanie nie tworzy nieograniczonej historii w atrybutach encji i nie ujawnia danych poufnych.
- Analiza przez MCP jest traktowana jako weryfikacja zaobserwowanego przebiegu, a nie dowód poprawności wszystkich możliwych scenariuszy.


## 10. Scenariusze testowe

| Scenariusz | Oczekiwane zachowanie |
|---|---|
| Po zamknięciu zaworu temperatura nadal rośnie, ale trend zmniejsza się względem trendu odniesienia o co najmniej 0,1°C/30 min | Diagnostyka kończy się prawidłowo |
| Trend osiąga strefę od −0,2 do +0,2°C/30 min, nawet jeśli nie zmniejszył się względem trendu odniesienia o skonfigurowany próg | Diagnostyka kończy się prawidłowo |
| Trend nie zmniejsza się względem trendu odniesienia o skonfigurowany próg i pozostaje poza strefą zerową | Diagnostyka trwa, bez zgłaszania błędu |
| Dla termostatu ustawiono indywidualny próg | Diagnostyka używa wartości tego termostatu, a nie wartości innego pomieszczenia |
| Kolejne pomiary wykazują niewielkie, stopniowe zmniejszanie trendu | Każdy pomiar jest porównywany z niezmiennym trendem odniesienia z początku monitorowania, a nie tylko z poprzednim pomiarem |
| Trend odniesienia nie jest dostępny w chwili 0 | Jest wyznaczany z pierwszego dostępnego przedziału pomiarowego (domyślnie 0–10 min) |
| Diagnostyka wyłączenia nadal trwa po 30 minutach | Wykonywana jest próba otwarcia i ponownego zamknięcia zaworu |
| Podczas oczekiwania na reset pojawia się zapotrzebowanie | Diagnostyka wyłączenia zostaje przerwana; normalne sterowanie ma pierwszeństwo |
| Zawór pozostaje otwarty w stanie fioletowym | Działa ten sam mechanizm analizy trendu; brak osobnego błędu |
| Diagnostyka włączenia wykrywa brak reakcji | Zachowanie identyczne jak przed zmianami; zgłaszany jest obecny błąd krytyczny |
| Po błędzie krytycznym upływają 2 godziny i pomieszczenie nadal wymaga grzania | Błąd zostaje skasowany; rozpoczyna się normalna próba grzania |
| Po błędzie krytycznym upływają 2 godziny, ale pomieszczenie nie wymaga grzania | Błąd zostaje skasowany, numer cyklu zapamiętany, grzanie nie jest wymuszane |
| Po skasowaniu błędu zapotrzebowanie pojawia się później | Termostat może normalnie rozpocząć grzanie; licznik cykli pozostaje zachowany |
| Kolejna próba ponownie kończy się błędem krytycznym | Rozpoczyna się następny cykl oczekiwania 2 godzin |
| Wykorzystano trzy cykle odzyskiwania | Brak kolejnych automatycznych prób; błąd pozostaje aktywny |
| HA zostaje uruchomiony ponownie | Licznik cykli może zostać wyzerowany; nie jest wymagane trwałe przechowywanie |

## 11. Poza zakresem

W ramach tej zmiany nie modyfikować:
- normalnego algorytmu sterowania zaworem;
- logiki histerezy;
- obecnej diagnostyki reakcji na włączenie grzania;
- globalnego zapotrzebowania na ciepło;
- istniejących nazw encji i sposobu prezentacji na dashboardzie;
- innych elementów integracji niezwiązanych z opisanym projektem.

## 12. Etapowanie

1. Weryfikacja niniejszego dokumentu przez użytkownika.
2. Dopiero po akceptacji – analiza szczegółów implementacyjnych w istniejącym kodzie.
3. Implementacja na osobnym branchu, bez bezpośrednich zmian w `develop`.
4. Testy scenariuszy opisanych w tym dokumencie.
5. Przegląd zmian przed ewentualnym PR.

**Dokument opisuje projekt, a nie zgodę na rozpoczęcie implementacji.** Do czasu osobnej akceptacji nie należy zmieniać kodu integracji.
