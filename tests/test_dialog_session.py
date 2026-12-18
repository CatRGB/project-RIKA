from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from rika_core.dialog_cli import corpus
from rika_core.dialog_model import DialogModel
from rika_core.dialog_session import DialogSession, load_projects

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "experiments/rika_dialog"


class DialogSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = DialogModel(corpus(DEMO / "corpus.json")["train"])
        cls.projects = load_projects(DEMO / "demo_projects.json")

    def test_project_followup_uses_topic_and_switches(self):
        session = DialogSession(self.model, self.projects)
        self.assertIn("PoP, Upload", session.reply("Kannst du mir bei Drive-Sync helfen?"))
        self.assertIn("Proof of Possession", session.reply("PoP"))
        self.assertIn("öffentlichen Schlüssel", session.reply("Was genau meinst du damit?"))
        self.assertIn("Dateien", session.reply("Nicht PoP, sondern Upload."))
        self.assertIn("empfangene Datei", session.reply("Mehr dazu"))
        self.assertIn("keine Aktionen", session.reply("Lösche den Upload"))

    def test_yes_or_no_after_offer_of_detail(self):
        session = DialogSession(self.model, self.projects)
        session.reply("Drive-Sync")
        session.reply("PoP")
        self.assertIn("öffentlichen Schlüssel", session.reply("Ja, bitte"))
        self.assertNotIn("öffentlichen Schlüssel", session.reply("Ja"))
        session.reply("Upload")
        self.assertIn("anderes Thema", session.reply("Nein, danke"))

    def test_topic_start_and_followup(self):
        session = DialogSession(self.model, self.projects)
        self.assertIn("bereit zu helfen", session.reply("Hey Rika, wie geht es dir?"))
        self.assertIn("Proof of Possession", session.reply("Was kannst du mir über PoP sagen?"))
        self.assertIn("öffentlichen Schlüssel", session.reply("Ja gerne"))
        session.reset()
        self.assertIn("Dateien", session.reply("Upload"))
        self.assertIn("Dateien", session.reply("Worum geht’s?"))

    def test_ambiguous_topic_asks_which_project(self):
        a = self.projects[0]
        b = replace(a, name="Anderes Projekt", aliases=(("anderes", "projekt"),))
        session = DialogSession(self.model, (a, b))
        self.assertIn("Welches Projekt", session.reply("Upload"))
        self.assertIsNone(session.project)

    def test_challenge_is_a_followup_to_pop(self):
        session = DialogSession(self.model, self.projects)
        session.reply("PoP")
        reply = session.reply("Was macht Challenge?")
        self.assertIn("einmalige Aufgabe", reply)
        self.assertIn("nur einmal", reply)

    def test_pasted_code_stays_one_message_and_is_not_executed(self):
        with tempfile.TemporaryDirectory() as d:
            checkpoint = Path(d, "model.json")
            self.model.save(checkpoint)
            fixture = ("def test_check():\n"
                       "    assert selected.verify(sig, msg) is None\n"
                       "    with pytest.raises(InvalidSignature):\n"
                       "        other.verify(sig, msg)\n"
                       'print("EXECUTED")\n'
                       "/end\n/quit\n")
            run = subprocess.run(
                [sys.executable, "-m", "rika_core.dialog_cli", "chat",
                 "--model", str(checkpoint)],
                cwd=ROOT, input=fixture, text=True, capture_output=True,
                check=True, timeout=5,
            )
            self.assertEqual(run.stdout.count("Codeblock."), 1)
            self.assertEqual(run.stdout.count("pytest.raises(InvalidSignature)"), 1)
            self.assertNotIn("EXECUTED", run.stdout)
            self.assertNotIn("nicht sicher beantworten", run.stdout)

    def test_new_followup_phrasings_and_missing_notes(self):
        session = DialogSession(self.model, self.projects)
        session.reply("PoP")
        self.assertIn("öffentlichen Schlüssel", session.reply("Ja klar, erzähl weiter"))
        self.assertIn("nur einmal", session.reply("Und wofür ist diese Aufgabe vom Server?"))
        self.assertIn("keine Antwort", session.reply("Welche Endpunktnamen haben wir entschieden?"))
        self.assertIn("Dateien", session.reply("Moment, nicht das, ich meinte den Datei-Upload."))
        session.reset()
        self.assertNotIn("Dateien", session.reply("Und danach?"))

    def test_quiz_grades_short_replies_and_does_not_leak_between_topics(self):
        session = DialogSession(self.model, self.projects)
        self.assertIn("A, B oder C", session.reply("Quiz zu PoP"))
        self.assertIn("Genau.", session.reply("B"))
        self.assertIn("A, B oder C", session.reply("Verständnisfrage"))
        self.assertIn("Richtig ist B", session.reply("Antwort A"))
        session.reply("Quiz")
        session.reply("Upload")
        self.assertNotIn("Genau.", session.reply("B"))
        session.reply("PoP")
        session.reply("Quiz")
        session.reset()
        self.assertNotIn("Genau.", session.reply("B"))

    def test_planning_collects_two_answers(self):
        s = DialogSession(self.model)
        self.assertIn("dein Ziel", s.reply("Hilf mir beim Planen"))
        self.assertIn("Bis wann", s.reply("Die Upload-Anzeige fertig machen"))
        self.assertIn("Ja, ich bin da", s.reply("Rika?"))
        result = s.reply("Noch offen")
        self.assertIn("Die Upload-Anzeige fertig machen", result)
        self.assertIn("Termin „noch offen“", result)
        self.assertIsNone(s.stage)

    def test_project_context_not_shared_or_preserved_after_reset(self):
        s1, s2 = (DialogSession(self.model, self.projects) for _ in range(2))
        s1.reply("Drive-Sync")
        self.assertNotIn("Signatur", s2.reply("Wie genau?"))
        self.assertNotIn("PoP, Upload", DialogSession(self.model).reply("Drive-Sync"))
        self.assertIn("Signatur", s1.reply("PoP"))
        s1.reset()
        self.assertNotIn("Signatur", s1.reply("Wie genau?"))
        self.assertIsNone(s1.project)

    def test_invalid_project_file_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "bad.json")
            p.write_text('{"projects":[{"name":"foo","topics":[]}]}')
            with self.assertRaises(ValueError):
                load_projects(p)

    def test_cli_retains_context_until_reset(self):
        with tempfile.TemporaryDirectory() as d:
            checkpoint = Path(d, "model.json")
            self.model.save(checkpoint)
            run = subprocess.run(
                [sys.executable, "-m", "rika_core.dialog_cli", "chat",
                 "--model", str(checkpoint), "--projects", str(DEMO / "demo_projects.json")],
                cwd=ROOT, input="Drive Sync\nPoP\nWie genau?\n/reset\nWie genau?\n/quit\n",
                text=True, capture_output=True, check=True, timeout=5,
            )
            self.assertEqual(run.stdout.count("Proof of Possession"), 1)
            self.assertIn("öffentlichen Schlüssel", run.stdout)
            self.assertIn("Gesprächskontext zurückgesetzt", run.stdout)
