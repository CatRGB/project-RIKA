# RIKA Dialog v3: begrenzter lokaler Dialogmodus

Der Modus wird aus eigenen deutschsprachigen Beispieldialogen trainiert.
Er lernt Gewichtungen für Wörter, Wortpaare und Buchstabenfolgen und
ordnet die Eingabe einer Antwortkategorie zu. Die Antworten stammen aus
dem Trainingssatz; er formuliert nicht frei. Bei geringer Ähnlichkeit
oder konkurrierenden Treffern fragt RIKA nach, statt zu raten.
Der bisherige Wortstück-Generator bleibt getrennt.

## Start auf der RIKA-VM

```sh
python3 -m rika_core.dialog_cli reply 'Guten Morgen, RIKA!'
python3 -m rika_core.dialog_cli reply 'Kannst du mir beim Planen helfen?'
python3 -m rika_core.dialog_cli evaluate --corpus experiments/rika_dialog/corpus.json
```

Der lokale Stand ist eingerichtet; bei einer neuen Installation:

```sh
python3 -m rika_core.dialog_cli train --corpus experiments/rika_dialog/corpus.json
```

Das trainierte Modell liegt standardmäßig unter
`~/.local/share/rika/models/dialog-v3.json`. Es speichert die gelernten
Gewichte und den Antwortbestand. Beim Laden wird nicht nachtrainiert.
Es benötigt nur Python, keine GPU, keinen Modellserver und keine
Datenbank. Echte Chatverläufe wurden nicht als Trainingsdaten genutzt.

## Abnahme auf der VM

91 Trainingsbeispiele über neun Kategorien, 26 Entwicklungsbeispiele
und 42 getrennte Testformulierungen. Die Schwelle ist unverändert.
Die normalisierten Eingaben der Splits überschneiden sich nicht.

- 40 von 42 Testanfragen wurden wie beabsichtigt zugeordnet.
- Alle 14 unbekannten Testanfragen lösten eine Rückfrage aus; zwei
  bekannte Anfragen fielen ebenfalls auf die Rückfrage zurück.
- Ein einzelnes „RIKA?“ zählt als Ansprache. Vor einer längeren Anfrage
  wird der Name für die Zuordnung weggelassen; er verdeckt keine Anfrage.
- Neue Formulierungen für Begrüßung und Planung lösen passende Antworten
  aus. Weder Zusammenfassungen noch Projektaktionen werden ausgeführt.
- Der Test ist klein und synthetisch. Er belegt keinen allgemeinen
  Sprachassistenten, kein Gedächtnis über mehrere Nachrichten und
  keine garantierte Erkennung unbekannter Anfragen.

## Schnittstelle

```python
from rika_core.dialog_model import DEFAULT_DIALOG_MODEL, DialogModel

model = DialogModel.load(DEFAULT_DIALOG_MODEL)
assert model.capability == "limited-dialog"
result = model.reply("Guten Morgen, RIKA!")
# result.text ist die Antwort; result.intent ist die erkannte Kategorie
# oder "unknown" bei einer Rückfrage.
```

Denkbarer Einbau: als ausdrücklich gekennzeichneter, optionaler Modus
„Dialog-Demo“, nicht als automatische Antwort für alle Chats.
Beim Start einmal laden; bei abweichendem oder beschädigtem Stand
(`ValueError`) bzw. fehlender Datei (`OSError`) den Modus deaktivieren.
Nach dem Laden arbeitet `reply` rein lokal und führt keine Befehle aus.
`rika-dev` wurde nicht geändert.

## Mehrere Nachrichten im selben Gespräch

```sh
python3 -m rika_core.dialog_cli chat --projects experiments/rika_dialog/demo_projects.json
```

Beispielfolge: „Kannst du mir bei Drive-Sync helfen?“ → „PoP“ →
„Was genau meinst du damit?“ → „Nicht PoP, sondern Upload.“
RIKA merkt sich das Thema und greift bei der Rückfrage auf den passenden
Abschnitt der gewählten Projektbeschreibung zurück. Der Pfad ist optional.
Ohne `--projects` werden keine Projekte geladen. Die Datei enthält
kurze Demonstrationsnotizen, keinen Repository-Inhalt. Ein eindeutiges Stichwort wie „Upload“
reicht jetzt für den Einstieg. Bei mehreren passenden Projekten fragt
RIKA nach. „Ja gerne“ beantwortet die zuletzt gestellte Detailfrage.
Der Befehl `reply` kann ebenfalls `--projects` verwenden, hält aber
zwischen getrennten Aufrufen keinen Gesprächskontext.

Auch ohne Projektdatei hält „Hilf mir beim Planen“ zwei Antworten
zusammen: RIKA fragt nach dem Ziel, danach nach dem Termin, und nennt
beides in der nächsten Nachricht. Der Termin wird als Text festgehalten,
nicht als Kalendereintrag.

Der Dialog erinnert sich nur innerhalb des laufenden Prozesses.
`/reset` und „Thema wechseln“ setzen den Kontext zurück; `/quit` beendet.
Keine Nachrichten werden gespeichert, und es gibt keinen Zugriff auf
Repos, Dateien außer der explizit gewählten Projektbeschreibung oder
Werkzeuge. Die Gesprächslogik deckt definierte Abläufe ab, keine freien
Dialoge zu beliebigen Themen. Für eine spätere Oberfläche eine getrennte
`DialogSession` pro Chat verwenden; das Modell kann geteilt werden.

### Code und Rückfragen

Mehrzeiligen Python-Code mit `/paste` beginnen, dann den Block einfügen
und auf einer eigenen Zeile mit `/end` abschließen. Beim Einstieg mit
`def`, `class` oder einem Markdown-Codezaun wird der Blockmodus automatisch
geöffnet. `/cancel` verwirft den Puffer. Der Dialog verarbeitet den Block
einmal, erhält Einrückungen und führt ihn nie aus. Die statische
Erklärung ist auf einzelne Strukturen in Python-Signaturtests begrenzt.

Die Beispielnotizen zu PoP enthalten eine Rückfrage zu „Challenge“.
RIKA erklärt, warum eine korrekte Signatur und ein frischer Nachweis
zwei verschiedene Prüfungen sind.

### Tutor in `rika-dev`

1. Einen Chat öffnen und oben **Tutor: aus** anklicken.
2. **Ohne Projektnotizen** oder **Mit Demo-Notizen** wählen. Nur bei der
   zweiten Auswahl werden die mitgelieferten Drive-Sync-Beispielnotizen
   geladen. RIKA greift nicht auf das Repo zu.
3. Über **Code** kann ein mehrzeiliger Block im Editor eingefügt werden.
   **Code senden** speichert ihn unverändert als eine Nachricht und
   liefert eine statische Erklärung; der Code wird nicht ausgeführt.

Frage und Antwort werden gemeinsam im selben MariaDB-Chat gespeichert;
der Absender der Antwort ist **RIKA Tutor**. Neue Chats starten ohne
Tutor. Wenn du ihn einschaltest, bleiben der Modus und die ausgewählte
Notiz für diesen Chat nach einem Neustart gespeichert. Nur das laufende
Thema und offene Fragen oder Quizze beginnen neu. Der Tutor übernimmt
keine alten Chattexte als Kontext oder Trainingsdaten.

Für eigene Notizen: Eine Datei wie `mein-projekt.json` aus
`project_template.json` erstellen und in `~/.config/rika/projects/`
legen. Beim Einschalten nur den Dateinamen eintragen und **Laden**
wählen. Die Datei enthält ausschließlich die Selbstbeschreibung und
Themennotizen, die RIKA in Antworten verwenden darf. Keine Zugangsdaten
eintragen. RIKA folgt keinen Verknüpfungen und sucht nicht auf anderen
Pfaden. Fehlt die Datei später, bleibt der Entwurf stehen, bis du die
Notiz neu auswählst oder den Tutor ausschaltest.

Für bestehende Debian-Installationen einmalig mit dem zuständigen
MariaDB-Administratorkonto aus dem Projektordner anwenden:

```sh
sudo mariadb rika < migrations/001_tutor_preferences.sql
```

Der normale Chat funktioniert auch ohne Migration. Gespeicherte
Tutor-Einstellungen benötigen die Tabelle `tutor_preferences` und
die üblichen Lese-, Einfüge- und Löschrechte für den RIKA-Datenbankbenutzer.

Mit Demo-Notizen startet **Quiz zu PoP** eine Verständnisfrage samt
drei Antwortoptionen. Ein einzelnes **A**, **B** oder **C** wird nur
gewertet, wenn in diesem Chat gerade eine Frage offen ist. Der Tutor
erklärt die Lösung. Themenwechsel, Ausschalten oder Neustart verwerfen
ein begonnenes Quiz; ein geschlossener Code-Editor nicht.

Bei der Challenge-Übung erkennt der Tutor einfache Tests, in denen eine
Variable über `secrets.token_bytes(...)` erzeugt und anschließend mit
`assert len(...)` und `assert isinstance(..., bytes)` geprüft wird. Eine
bloße `print(...)`-Zeile zählt nicht als Test und wird nicht als
Projektfrage behandelt. Der Tutor nennt fehlende Prüfungen oder
widersprüchliche Byte-Anzahlen, führt aber weder den Block noch pytest aus.

Bei einer ausdrücklich auf Code bezogenen Rückfrage wie „Erinnerst du
dich an meinen letzten Test?“ schaut der eingeschaltete Tutor in
höchstens 12 passende gespeicherte mehrzeilige Eingaben dieses Chats.
Bei einem genannten Testnamen muss der Funktionsname genau passen.
Die Kurzprüfung geschieht statisch. Der Verlauf wird weder als
allgemeines Gedächtnis geladen noch zum Training verwendet. Bereits
gespeicherte Testfassungen werden von später erwähnten, noch nicht
eingefügten Änderungen unterschieden.

### Code und Rückfragen im Tutor

In `rika-dev` den Tutor für den gewünschten Chat einschalten und Python über
**Code** einfügen. Auch erkannte Python-Blöcke in der mehrzeiligen Eingabe werden
statisch gelesen. RIKA nennt etwa Funktionen, Aufrufe, Rückgaben und Fehlerzweige.
Bei Rückfragen wie „Was macht `jwt.decode`?“ bezieht sie sich auf den letzten
lesbaren Block dieses Chats. „Code vergessen“ oder „Thema wechseln“ setzt diesen
laufenden Bezug zurück; er wird beim Neustart nicht automatisch wiederhergestellt.
Die gezielte Suche nach einem früher gespeicherten Test bleibt davon getrennt.
Das ist keine Laufzeitprüfung: Eingefügter Code wird weder importiert noch ausgeführt.

Enter macht einen Absatz. Senden geht über die Schaltfläche, F2 oder Strg+Enter.
Während einer Tutor-Antwort zeigt nur der betreffende Chat „RIKA denkt nach …“.
