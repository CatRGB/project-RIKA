# RIKA: CPU-Vergleich für Zeichenmodelle

Im Projektordner:

```sh
python3 -m experiments.rika_char.benchmark
python3 -m unittest discover -s tests -p test_character_benchmark.py -v
```

Der Versuch läuft mit der Python-Standardbibliothek auf einer CPU, ohne
vortrainierte Gewichte, Modellserver, Netzwerk oder RIKA-Chatdaten.
Die 22 deutschen Beispieltexte wurden für diesen Vergleich geschrieben.
16 ganze Dokumente (2.653 Zeichen) dienen dem Training, 6 separate Dokumente
(955 Zeichen) dem Test. Anfangskontexte werden pro Dokument zurückgesetzt.
Das Vokabular kommt nur aus den Trainingsdaten. Zwei ungesehene Testzeichen
werden als gemeinsames Unbekannt-Symbol bewertet.

## Messung auf der RIKA-VM

| Vorherige Zeichen | Bits/Zeichen im Test ↓ | Training (ms) | Auswertung (ms) | Python-Speicherspitze (KiB) |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 4,463 | 2,12 | 1,15 | 6,1 |
| 1 | 3,524 | 5,79 | 4,10 | 33,3 |
| 2 | 3,184 | 10,67 | 5,43 | 182,8 |
| 3 | 3,216 | 20,37 | 6,79 | 601,4 |

Weniger Bits pro Zeichen bedeutet eine bessere Vorhersage auf diesen
Testdaten. Der Vergleich benutzt für alle Varianten dieselben Zähldaten:
Grundhäufigkeiten werden geglättet, und seltene/lange Kontexte mischen ihre
Verteilung mit kürzeren Kontexten. Die Reihenfolge-1-Baseline ist ein
zählbasiertes Bigramm, nicht das alte per Gradientenabstieg trainierte Modell.
Gemessen wird der Median von sieben Läufen ohne Speicher-Tracing.
Die separat gemessene Python-Speicherspitze enthält nicht den gesamten
Interpreter oder den Betriebssystemspeicher.

Zwei vorherige Zeichen lagen rund 9,7 % unter der Ein-Zeichen-Baseline und
waren auf allen sechs Testdokumenten besser als die Baseline. Drei Zeichen
lagen insgesamt knapp hinter zwei, aber auf zwei der sechs Dokumente vorn.
Das ist ein erster Richtungsbefund, keine belastbare Architekturentscheidung
und kein Chatmodell. Vor einer Integration sollte der Vergleich auf mehr und
abwechslungsreicheren Texten mit einem neuen, getrennten Testsplit laufen.

## Zweiter Versuch: neuer und größerer Textbestand

```sh
python3 -m experiments.rika_char.benchmark --corpus experiments/rika_char/extended_corpus.json
```

Der zweite, eigens für RIKA geschriebene Textbestand teilt 60 neue Dokumente in
48 zum Trainieren und 12 zum Testen. Er enthält kurze Erzählungen, Hinweise,
Anleitungen und Nachrichten; keine Texte aus der ersten Messung und keine
Chatverläufe. Das volle Training hat 13.939 Zeichen, der Test 3.474 Zeichen.
Das sind rund 5,3-mal so viele Trainingszeichen und 3,6-mal so viele
Testzeichen wie im ersten Versuch.

| Vorherige Zeichen | Bits/Zeichen im neuen Test ↓ | Training (ms) | Auswertung (ms) | Python-Speicherspitze (KiB) |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 4,441 | 10,84 | 4,26 | 6,1 |
| 1 | 3,383 | 27,31 | 14,56 | 41,0 |
| 2 | 2,883 | 44,57 | 19,25 | 315,7 |
| 3 | 2,706 | 76,15 | 23,91 | 1.355,5 |

Drei Zeichen liegen diesmal vorn: rund 6,2 % weniger Bits pro Zeichen als
zwei und bessere Werte auf 11 von 12 Testtexten. Das Training bleibt auf der
VM unter 0,1 Sekunden; die gemessene Python-Speicherspitze ist rund 4,3-mal
so hoch wie mit zwei Zeichen.

Mit `--train-docs 16` bzw. `--train-docs 32` trainiert derselbe Befehl nur
auf dem jeweiligen Anfang der Trainingsliste. Die 12 Testtexte ändern sich
dabei nicht:

| Trainingsdokumente | Trainingszeichen | Unbekannte Testzeichen | 2 Zeichen (bpc) | 3 Zeichen (bpc) |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 4.671 | 5 | 3,089 | 3,028 |
| 32 | 9.262 | 1 | 2,950 | 2,824 |
| 48 | 13.939 | 0 | 2,883 | 2,706 |

Auf diesem Datenbestand wächst der Vorsprung. Die Teilmengen ändern zugleich
die Textmischung und den Zeichenvorrat; das ist kein isolierter Nachweis eines
reinen Mengeneffekts. Zwischen erstem und zweitem Versuch ändern sich auch
die Testtexte, daher sollte man die absoluten Werte nicht als direkten
Fortschrittsvergleich lesen. Drei Zeichen sind der Kandidat für einen
weiteren Vergleich, nicht schon eine Architekturentscheidung. Die
Messung testet Vorhersagen für echte nächste Zeichen, keine Textqualität
oder Chatantworten.

## Selbst Text erzeugen

```sh
python3 -m experiments.rika_char.generate 'Morgen ' --seed 7 --length 70
```

Der Befehl trainiert das Zeichenmodell bei jedem Start lokal auf dem
Trainingsanteil des größeren Textbestands. Danach zieht es jeweils ein neues
Zeichen aus der vorhergesagten Verteilung und benutzt es als Teil des nächsten
Kontexts. Standardmäßig sieht es drei vorherige Zeichen. Der Startwert
(`--seed`) macht einen Lauf reproduzierbar. Über `--context 2` lässt sich mit
dem kleineren Modell vergleichen; `--temperature` ändert, wie oft weniger
wahrscheinliche Zeichen gezogen werden. Der Generator stoppt nach der
angeforderten Zeichenanzahl, nicht an einer erkannten Satzgrenze.

Ein reproduzierbarer Anfang mit dem obigen Befehl:

> Morgen Schatt das Blechnunglass Wasser dem beide hinter Vom Wasser obereiten

Drei Seeds (7, 17, 27) wurden mit jeweils zwei und drei Kontextzeichen
ausprobiert. Beide Varianten erzeugen erkennbare Wörter, Wortreste,
Wiederholungen und Satzabbrüche. Die bessere Vorhersage im Benchmark
bedeutet nicht, dass die freien Texte schon sinnvoll sind. Ein als Frage
formulierter Starttext führte zu einer Fortsetzung, nicht zu einer Antwort.
Diese Demo ist nicht an `rika-dev` angebunden oder mit der Chat-Datenbank
verbunden. Auch beim Samplen werden keine Testdaten zum Trainieren benutzt.

## Vergleich mit ganzen Wörtern

```sh
python3 -m experiments.rika_char.word_demo 'Morgen ' --seed 17
```

Der zweite Generator benutzt denselben Trainingsanteil und standardmäßig
zwei vorherige Wort- oder Satzzeichentokens. Groß- und Kleinschreibung
bleiben getrennt. Das Modell zieht nur ganze, im Training beobachtete Wörter
oder Satzzeichen. Es kann daher kein neues Wort wie „Blechnunglass“ bilden,
kann aber auch keine noch unbekannte Wortform ausgeben. Im getrennten
Testbestand waren 209 von 530 Wortvorkommen (rund 39 %) unbekannt, ohne
Satzzeichen und mit beibehaltener Groß- und Kleinschreibung.

Mit Start `Morgen ` und Seed 17 begann das Zeichenmodell mit
„Morgen die len Beteillontang …“. Das Wortmodell erzeugte:
„Morgen abstellen möchten, hinterlassen Sie den Wagen am Dienstagabend
abholen. Gib das Öl“. Die Wörter sind vollständig, doch der Satz mischt
Hälften aus unterschiedlichen Beispielen. Das ist keine Chatantwort.
Die Ausgabelänge wird hier in Tokens statt Zeichen gezählt, und eine
Wort-Fehlerrate wäre mit den Bits pro Zeichen nicht direkt vergleichbar.
Als nächste getrennte Versuchsvariante bieten sich lernbare Wortstücke an:
Sie können bekannte Teile kombinieren, ohne nur ganze Wörter zu speichern.

## Vergleich mit gelernten Wortstücken

```sh
python3 -m experiments.rika_char.piece_demo 'Morgen ' --seed 17
```

Der Tokenizer beginnt mit einzelnen Zeichen und fasst häufig benachbarte
Paare innerhalb von Wörtern zusammen. Leerzeichen und Satzzeichen bleiben
getrennt. Es werden nur die 48 Trainingsdokumente benutzt; gleiche
Paarhäufigkeiten werden deterministisch aufgelöst. Nach 96 Zusammenfassungen
enthält der Zeichenvorrat 156 Zeichen und Stücke zusammen.
„Blechnunglass“ wird zu `B | le | ch | n | ung | l | ass`, obwohl das
Wort nicht im Training stand. Nicht gesehene Zeichen bleiben beim Zerlegen
erhalten und zählen für das Modell gegebenenfalls als unbekannt.

Die 12 Testtexte ergaben 2.228 Stücke, davon war keines außerhalb des
Vokabulars. Das misst nur die Darstellbarkeit: Beim reinen Wortmodell waren
209 von 530 Wortvorkommen unbekannt. Die Einheiten sind verschieden und
diese Zahlen sagen nichts über passende Satzfortsetzungen aus.

Mit dem Befehl oben beginnt die Ausgabe mit „Morgen kurz sofort nicht langen,
weil sie möchten, damit wird ungen Stelle“. Bei Seeds 7 und 27 entstehen
ebenfalls Wortreste und abgebrochene Sätze. Die Wortstücke beheben die starre
Wortliste, aber der Kontext von drei Stücken ist zu kurz, um einen ganzen
Satz zusammenzuhalten. Die Demo bleibt getrennt von `rika-dev`.
