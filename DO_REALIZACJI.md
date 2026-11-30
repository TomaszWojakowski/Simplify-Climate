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
