# Projekt infrastruktury testów automatycznych Simplify Climate

**Status:** propozycja do rozważenia – realizacja odłożona na późniejszy termin  
**Repozytorium:** `TomaszWojakowski/Simplify-Climate`  
**Branch:** `feature/heating-diagnostics-design`  
**Powiązany projekt:** [Projekt modyfikacji diagnostyki ogrzewania](heating-diagnostics-design.md)

## 1. Cel

Celem jest przygotowanie powtarzalnego środowiska, w którym można automatycznie sprawdzać logikę Simplify Climate przed instalacją nowej wersji w produkcyjnym Home Assistant.

Testy mają wykrywać regresje i błędy w scenariuszach sterowania oraz diagnostyki, w tym w sytuacjach trudnych lub ryzykownych do wywołania na fizycznym kotle i zaworach.

Dokument opisuje propozycję infrastruktury i zakres testów. **Nie stanowi zgody na rozpoczęcie implementacji ani zmianę kodu integracji.** Realizacja może zostać podjęta w innym terminie po osobnej decyzji.

## 2. Gdzie uruchamiać testy

### 2.1. GitHub Actions – podstawowe środowisko CI

Podstawowym miejscem uruchamiania testów powinien być GitHub Actions w repozytorium Simplify Climate.

GitHub Actions uruchamia workflow na tymczasowej maszynie wirtualnej (np. Ubuntu). Workflow przygotowuje środowisko Pythona, instaluje wymagane zależności i uruchamia testy. Nie jest potrzebny kompilator Pythona ani dodatkowy serwer użytkownika – Python wykonuje kod testów, a `pytest` odpowiada za ich wykrywanie i uruchamianie.

Workflow powinien uruchamiać się:
- przy pushu do gałęzi przeznaczonych do rozwoju;
- przy utworzeniu lub aktualizacji Pull Requestu;
- opcjonalnie ręcznie z poziomu GitHub Actions.

Wynik powinien być widoczny w GitHub jako status kontroli dla commita/PR. Nieudane wymagane testy powinny blokować uznanie PR za gotowy do scalenia, jeśli repozytorium będzie miało włączone odpowiednie reguły ochrony.

### 2.2. Testowe środowisko Home Assistanta

Do testów integracyjnych należy wykorzystać testowe mechanizmy Home Assistant Core, przede wszystkim `pytest` oraz `pytest-homeassistant-custom-component` (lub aktualny, zalecany odpowiednik zgodny z docelową wersją HA).

Testy tworzą izolowaną instancję Home Assistanta w procesie testowym. Nie uruchamiają ani nie modyfikują produkcyjnej instancji HA użytkownika.

Takie środowisko pozwala testować ładowanie integracji, encje, konfigurację, rejestry HA, wywołania usług i współpracę z mechanizmami platformy.

### 2.3. Docker jako opcjonalny etap

Jeżeli później okaże się, że część przypadków wymaga uruchomienia pełniejszego środowiska HA, można rozważyć dodatkowy job z Home Assistant Core w Dockerze.

Nie jest to wymagane na początku. Pełny HAOS w maszynie wirtualnej (np. VirtualBox/Proxmox) również nie jest warunkiem uruchomienia podstawowego zestawu testów.

## 3. Rodzaje testów

### 3.1. Testy jednostkowe

Testują małe, odizolowane fragmenty logiki na kontrolowanych danych. Powinny być szybkie i nie wymagać uruchamiania pełnego Home Assistanta.

Zakres:
- obliczanie trendu temperatury i przeliczanie go na wspólny przedział 30 minut;
- wyznaczanie trendu odniesienia z pierwszego dostępnego przedziału, a nie z pojedynczego pomiaru;
- porównanie aktualnego trendu z niezmiennym trendem odniesienia;
- indywidualny próg termostatu;
- granice strefy zerowej −0,2 do +0,2°C/30 min, włącznie;
- decyzja o zakończeniu albo kontynuowaniu diagnostyki;
- liczenie i ograniczenie cykli automatycznego odzyskiwania;
- walidacja wartości konfiguracyjnych.

Testy powinny obejmować wartości typowe, graniczne, brakujące dane i nieprawidłowe sekwencje pomiarów.

### 3.2. Testy scenariuszowe logiki termostatu

Testują całe sekwencje zachowania, z kontrolowanym zegarem i symulowanymi odpowiedziami urządzeń.

Przykładowe scenariusze:
- zamknięcie zaworu, dalszy wzrost temperatury i późniejsze osiągnięcie kryterium prawidłowego zakończenia;
- brak spełnienia kryteriów – diagnostyka trwa, ale nie powstaje błąd krytyczny;
- cykliczna próba resetu zaworu po 30 minutach;
- nowe zapotrzebowanie podczas monitorowania – anulowanie diagnostyki i pierwszeństwo normalnego sterowania;
- anulowanie timerów i unieważnienie poprzedniej generacji operacji;
- brak potwierdzenia polecenia Aqary, opóźnione potwierdzenie i potwierdzenie nieaktualnej operacji;
- błąd krytyczny, upływ dwóch godzin i automatyczne skasowanie błędu;
- upływ dwóch godzin bez zapotrzebowania – błąd zostaje skasowany, licznik cykli zachowany, grzanie nie jest wymuszane;
- późniejsze pojawienie się zapotrzebowania po skasowaniu błędu;
- trzy nieudane cykle odzyskiwania i pozostawienie błędu do ręcznej interwencji;
- restart HA – licznik może zostać wyzerowany zgodnie z przyjętym projektem.

Zegar testowy powinien umożliwiać przesuwanie czasu bez rzeczywistego oczekiwania 30 minut lub dwóch godzin.

### 3.3. Testy integracyjne Home Assistanta

Testują integrację uruchomioną w testowej instancji HA, a nie tylko pojedyncze funkcje.

Zakres:
- poprawne załadowanie platformy i utworzenie encji;
- poprawne odczytanie konfiguracji i wartości domyślnych;
- zmiana stanów i atrybutów encji;
- uruchamianie i anulowanie zadań/timerów;
- poprawna współpraca z mechanizmem usług i zdarzeń HA;
- prawidłowe sprzątanie zadań po zakończeniu lub anulowaniu operacji;
- poprawne zapisy diagnostyczne w logach.

## 4. Symulator Aqary i pozostałych zależności

Testy nie powinny sterować prawdziwymi zaworami ani kotłem.

Należy przygotować atrapę (mock/fake) urządzenia Aqara, która pozwala testowi kontrolować odpowiedź urządzenia. Symulator powinien umożliwiać co najmniej:
- natychmiastowe przyjęcie nastawy;
- przyjęcie nastawy z opóźnieniem;
- brak odpowiedzi;
- odrzucenie lub niezgodność nastawy;
- zmianę raportowanego stanu zaworu;
- odpowiedź dotyczącą starej operacji po tym, jak została już anulowana.

Czujnik temperatury powinien być podstawiany kontrolowanymi wartościami, tak aby test mógł odtwarzać dowolny przebieg temperatury. Globalne zapotrzebowanie i pozostałe termostaty należy symulować jako kontrolowane stany/encje.

Symulacja ma odwzorowywać kontrakt, którego oczekuje Simplify Climate od urządzeń i HA. Nie powinna udawać, że potwierdza niezawodność fizycznego sprzętu lub sieci Zigbee.

## 5. Organizacja testów w repozytorium

Proponowana struktura:

```text
Simplify-Climate/
├── custom_components/
│   └── simplify_climate/
│       └── ...
├── tests/
│   ├── conftest.py
│   ├── test_trend_calculation.py
│   ├── test_heating_diagnostics.py
│   ├── test_cooling_monitor.py
│   ├── test_aqara_operations.py
│   ├── test_error_recovery.py
│   ├── test_entities_and_config.py
│   └── test_diagnostic_logging.py
├── requirements_test.txt
└── .github/
    └── workflows/
        └── tests.yaml
```

Nazwy plików są propozycją i mogą zostać dopasowane do faktycznego podziału kodu.

Zależności testowe powinny być zapisane i kontrolowane w repozytorium. Wersje Pythona, Home Assistant Core i pakietów testowych należy dobrać do wersji HA wspieranych przez integrację oraz jej manifestu. Nie należy bezrefleksyjnie instalować najnowszych wersji, jeśli nie są zgodne z deklarowanym zakresem wsparcia.

## 6. Workflow GitHub Actions

Proponowany przebieg workflow:

1. Pobranie repozytorium i aktualnego commita.
2. Przygotowanie odpowiedniej wersji Pythona.
3. Instalacja zależności z pliku testowego.
4. Uruchomienie testów jednostkowych.
5. Uruchomienie testów scenariuszowych i integracyjnych.
6. Zwrócenie kodu zakończenia oraz raportu wyników.
7. Udostępnienie statusu w commicie/PR.

Na początku wystarczy jedna konfiguracja środowiska odpowiadająca podstawowej wspieranej wersji HA. W przyszłości można dodać macierz testów dla kilku wspieranych wersji Home Assistant/Pythona, jeśli będzie to uzasadnione kompatybilnością integracji.

Testy nie mogą wymagać sekretów, dostępu do prywatnej sieci użytkownika ani połączenia z jego produkcyjnym HA.

## 7. Powiązanie z diagnostyką i MCP

Testy automatyczne i diagnostyka dostępna przez MCP rozwiązują różne problemy:

- **Testy automatyczne** sprawdzają kontrolowane scenariusze, w tym przypadki, które nie wystąpiły w rzeczywistym domu.
- **Atrybut debug** pokazuje bieżącą fazę, parametry i ostatnią decyzję integracji.
- **Logi integracji** pozwalają odtworzyć przebieg rzeczywiście zaobserwowanych zdarzeń.
- **MCP** umożliwia odczyt bieżących stanów i dostępnych logów HA, ale nie zapewnia automatycznie pełnej historii zmian wszystkich encji.

Projekt rozszerzenia debug i logowania jest opisany w dokumencie [Projekt modyfikacji diagnostyki ogrzewania](heating-diagnostics-design.md).

Wynik testów automatycznych nie powinien być utożsamiany z potwierdzeniem poprawnej pracy fizycznej Aqary, sieci Zigbee ani kotła. Po instalacji wersji testowej nadal potrzebna jest obserwacja rzeczywistej pracy w HA.

## 8. Kryteria akceptacji infrastruktury

- Testy można uruchomić jednym poleceniem lokalnie, np. `pytest`.
- GitHub Actions automatycznie uruchamia zestaw testów dla wskazanych pushy i PR.
- Testy działają bez fizycznej Aqary, kotła i połączenia z produkcyjnym HA.
- Można deterministycznie symulować odpowiedzi Aqary, wartości temperatury i upływ czasu.
- Testy obejmują kluczowe scenariusze logiki oraz anulowanie nieaktualnych operacji.
- Wynik testów jest czytelny i powiązany z konkretnym commitem.
- Niepowodzenie testów jest widoczne jako niezaliczony status workflow.
- Zależności i wersje środowiska testowego są jawnie określone.
- Uruchomienie testów nie zmienia konfiguracji ani stanu produkcyjnego Home Assistanta.

## 9. Etapowanie realizacji

1. **Etap A – przygotowanie podstaw:** ustalenie wspieranych wersji HA/Pythona, dodanie zależności testowych i minimalnego workflow GitHub Actions.
2. **Etap B – pierwszy test integracji:** uruchomienie obecnej wersji Simplify Climate w testowym HA i potwierdzenie poprawnego ładowania.
3. **Etap C – testy logiki:** dodanie testów jednostkowych trendu i podstawowych reguł diagnostycznych.
4. **Etap D – symulacja urządzeń:** przygotowanie atrap Aqary i czujników oraz testów całych scenariuszy.
5. **Etap E – rozszerzenie pokrycia:** testy błędów, odzyskiwania, timerów, anulowania operacji, encji i logowania.
6. **Etap F – utrzymanie:** aktualizacja zależności i testowanie wspieranych wersji HA przy zmianach integracji.

Etapy można realizować niezależnie od projektu zmian diagnostyki ogrzewania. Infrastrukturę testową warto przygotować tak, aby obejmowała również obecną logikę integracji i mogła służyć do przyszłych zmian.

## 10. Poza zakresem

Na tym etapie nie zakłada się:
- uruchamiania testów na produkcyjnym Home Assistant użytkownika;
- sterowania fizycznymi zaworami lub kotłem w ramach CI;
- automatycznego wdrażania wersji do HA po zaliczeniu testów;
- zastąpienia testów automatycznych obserwacją rzeczywistego działania;
- obowiązku natychmiastowej realizacji projektu.

**Dokument jest propozycją do późniejszej decyzji. Nie oznacza rozpoczęcia prac implementacyjnych.**
