# RIKA: lokales Sprachmodell v1

**Technischer Stand:** Als optionale Textfortsetzung integrierbar.
**Chatfreigabe:** Nein. Das Modell ist kein Assistent und darf nicht als
Antwortgeber oder für selbstständige Projektarbeit eingesetzt werden.

## Auf der VM ausprobieren

Der geprüfte Modellstand ist für das RIKA-Konto bereits lokal gespeichert.
Vom Projektordner aus:

```sh
python3 -m rika_core.model_cli complete 'Morgen ' --seed 17 --max-tokens 40
```

Eigener Lauf, falls das Modell noch nicht eingerichtet wurde:

```sh
python3 -m rika_core.model_cli train --corpus experiments/rika_char/extended_corpus.json
```

Zum Überschreiben des lokalen Modellstands muss beim Training ausdrücklich
`--replace` angegeben werden. Der Modellstand liegt außerhalb von Git in
`~/.local/share/rika/models/local-piece-v1.json`. Er enthält Zählwerte und
gelernte Wortstücke, keine vortrainierten Gewichte. Training und Inferenz
laufen ohne externe Pakete, Netzwerk oder Datenbank.

## Vertrag für die spätere Integration

```python
from rika_core.local_model import DEFAULT_MODEL, LocalLanguageModel, ModelFormatError

# Beim Aktivieren der Funktion einmal laden, nicht pro Nachricht erneut.
model = LocalLanguageModel.load(DEFAULT_MODEL)
assert model.capability == "text-completion"
result = model.complete("Der Schlüssel liegt ", max_new_tokens=40, seed=17)
# result.text ist nur neuer Text, nicht der übergebene Anfang.
# result.stop_reason ist "end" (gelerntes Ende) oder "length" (Limit).
```

In Textual Laden und Fortsetzen über `asyncio.to_thread` ausführen.
Bei fehlender Datei, Zugriffsfehlern (`OSError`) oder inkompatiblen
Modellen (`ModelFormatError`) die Funktion deaktivieren und eine
verständliche Fehlermeldung anzeigen. Eingabefehler kommen als
`ValueError`. Das Modell arbeitet nach dem Laden nur im Speicher.
Keine Chatnachrichten automatisch als Trainingsdaten verwenden und keine
Fortsetzung ungefragt als Nachricht speichern. Als experimentelle
Fortsetzung kennzeichnen; die Chatoberfläche ist unverändert.

## Abnahme auf der VM

48 Trainingsdokumente, 12 getrennte Testdokumente. Derselbe Wortstück-
Tokenizer und ein gelerntes Dokumentende für alle Varianten; kleinerer
Testwert ist besser. Die Einheit ist Bits pro Wortstück einschließlich
Dokumentenden, nicht die Bits pro Zeichen aus dem früheren Benchmark.

| Kontext (Wortstücke) | Test (Bits/Stück) |
| ---: | ---: |
| 3 | 4,1524 |
| 6 | 4,4151 |
| 12 | 4,4981 |

Drei Stücke bleiben auf diesem kleinen Datensatz die Standardeinstellung.
Der geprüfte Modellstand hat 203.949 Byte.

| Chatprobe, Seed 17 | Ergebnis mit Kontext 3 |
| --- | --- |
| Hey! | Keine erkennbare Begrüßung; generischer Text |
| Guten Morgen! | Identische Fortsetzung wie bei „Hey!“ |
| Kannst du mir beim Planen helfen? | Keine passende Hilfe oder Rückfrage |

Vor einer Freigabe als Chatantworten-Modell braucht RIKA eigene
Trainingsdialoge, getrennte Tests mit neuen Formulierungen und ein Modell,
das mehr als die letzten paar Wortstücke nutzen kann. Begrüßung,
passende Rückfrage, Kontextbezug und ein ehrlicher Umgang mit unbekannten
Fragen sollten dabei separat geprüft werden. Der geprüfte lokale
Textfortsetzungs-Kern kann bis dahin ohne Datenbank- oder UI-Änderung
ausprobiert werden.
