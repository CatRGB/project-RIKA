# Lokaler Lernversuch: PoP und Challenge

Für diesen Versuch wurden aus dem ausdrücklich freigegebenen
Drive-Sync-Lernchat vier Konzepte übernommen: Ablaufzeit, Einmaligkeit,
Besitz eines Schlüssels und eine kurze Testübung.
Alle Fragen und Antworten im Datensatz wurden neu formuliert.
Es sind keine Rohtranskripte, privaten Nachrichten, Geheimnisse, Links
zum Lernchat oder persönlichen Angaben enthalten.

Die experimentelle Datei `pop_learning_corpus.json` ergänzt die
bisherigen Beispiele um 34 Trainingsaufgaben, 4 Entwicklungsfragen
und 14 Testfragen. Der normale Dialog-Datensatz und Modell v3
bleiben unverändert.

```sh
candidate="$HOME/.local/share/rika/models/dialog-pop-candidate.json"
python3 -m rika_core.dialog_cli train \
  --corpus experiments/rika_dialog/pop_learning_corpus.json --model "$candidate"
python3 -m rika_core.dialog_cli evaluate \
  --corpus experiments/rika_dialog/pop_learning_corpus.json --model "$candidate"
```

Der erste Lauf erreichte 45/56 richtige Kategorien; alle 16 Anfragen
außerhalb des Umfangs wurden abgefangen. Auf den bisherigen 42
Testfragen blieb er bei 40/42; auf den 14 neuen Fragen bei 5/14
(darunter beide neuen unbekannten Anfragen). Die Trennung von
„abgelaufen“ und „schon verwendet“ war nicht zuverlässig. Die
Abnahmegrenze von 90 % wurde verfehlt. Der Kandidat ist deshalb
nicht als Tutor-Standard aktiviert. Der Datensatz dient als
separater, reproduzierbarer Lernversuch.
