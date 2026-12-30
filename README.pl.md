# X-Reader

Dodatek do [XBPM](https://github.com/XCalibrum/abpm): narzędzia do plików PDF dla agentów AI. Apache 2.0, tylko
darmowe biblioteki (bez AGPL). English: [README.md](README.md).

**Wymaga XBPM nowszego niż 0.7.0** (wydanie, w którym dodatki czytają i zapisują pliki).

## Instalacja

1. W XBPM otwórz **Ustawienia → Dodatki** i wybierz **Zainstaluj X-Reader** albo instalację z pliku ZIP (serwer nadal
   potrzebuje dostępu do PyPI po biblioteki).
2. Serwer MCP **X-Reader** i komendy lokalne pojawiają się same. Dodaj je do skilla, a skill daj agentowi.

## Narzędzia

`info`, `read`, `tables`, `arrange` (łączenie, dzielenie, przestawianie, obracanie), `stamp` (dopisanie tekstu,
podpisu, pieczęci albo znaku wodnego), `fill_form`. Plik podaje się jako
id, odnośnik `{"$file": …}` albo ścieżkę `attachments/…` przebiegu. Zmiany zawsze zapisują się jako **nowy plik**.

Komendy lokalne `x_reader_files` i `x_reader_read` działają na plikach PDF, które ktoś albo coś odkłada na serwerze
do `var/addons-data/x-reader/files`.

## W procesie

Poproś budowniczego XBPM, na przykład: „Proces, który bierze PDF, obraca go, dopisuje ZATWIERDZONE i oddaje plik”.
Proces ma parametr typu **Plik**, krok agenta ze skillem z serwerem X-Reader, a dalsze kroki biorą nowy plik z wyniku
narzędzia (`tool:<krok>.stamp.file`).

## Ograniczenia

Pliki do 10 MB. Skanów nie rozpoznaje. Nie poprawia tekstu wewnątrz PDF: popraw dokument źródłowy w X-Office i zamień
go na PDF. Wartości w formularzu rysuje przeglądarka PDF.

## Rozwój

```
pip install -r requirements.txt pytest
python -m pytest tests
python scripts/pack.py               # dist/x-reader.zip
```
