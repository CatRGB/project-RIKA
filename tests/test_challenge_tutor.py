from pathlib import Path
import unittest

from rika_core.dialog_cli import corpus
from rika_core.dialog_model import DialogModel
from rika_core.dialog_paste import inspect_paste, reply_about_saved_code, review_reference
from rika_core.dialog_session import DialogSession, load_projects

DEMO = Path(__file__).resolve().parents[1] / "experiments/rika_dialog"


class ChallengeTutorTests(unittest.TestCase):
    def test_only_print_is_not_an_assertion(self):
        feedback = inspect_paste(
            'def test_new_random_value():\n'
            '    value = secrets.token_bytes(24)\n'
            '    print(value.hex())\n'
        )
        self.assertIn("Länge", feedback)
        self.assertIn("noch keinen Assert für den Typ bytes", feedback)

    def test_valid_static_asserts_and_mismatch(self):
        template = ('def test_new_random_value():\n'
                    '    value = secrets.token_bytes(24)\n'
                    '    assert len(value) == {}\n'
                    '    assert isinstance(value, bytes)\n')
        matched = inspect_paste(template.format(24))
        self.assertIn("prüft auf 24 Bytes", matched)
        self.assertIn("prüft auch den Typ bytes", matched)
        self.assertIn("nicht ausgeführt", matched)
        self.assertIn("erwartet aber 16", inspect_paste(template.format(16)))

    def test_conditional_failure_counts_but_print_only_does_not(self):
        template = ('def test_check():\n'
                    '    value = secrets.token_bytes(24)\n'
                    '    if len(value) == 24 and isinstance(value, bytes):\n'
                    '        print("ok")\n'
                    '    else:\n'
                    '        {}\n')
        valid = inspect_paste(template.format('pytest.fail("wrong")'))
        self.assertIn("prüft auf 24 Bytes", valid)
        self.assertIn("prüft auch den Typ bytes", valid)
        invalid = inspect_paste(template.format('print("wrong")'))
        self.assertIn("Mir fehlt ein Assert", invalid)
        self.assertIn("noch keinen Assert für den Typ bytes", invalid)

    def test_uniqueness_requires_value_comparison(self):
        block = (
            "def test_separate_values():\n"
            "    a = secrets.token_bytes(24)\n"
            "    b = secrets.token_bytes(24)\n"
            "    assert len(a) == 24\n"
            "    assert len(b) == 24\n"
        )
        self.assertIn("keinen direkten Vergleich", inspect_paste(block))
        self.assertIn("Stichprobe, kein Beweis", inspect_paste(block + "    assert a != b\n"))
        reference = review_reference("Ich habe zwei len()-Asserts hinzugefügt")
        self.assertIn("separater Vergleich", reply_about_saved_code(reference, "Zwei len()", [block]))
        confirmed = reply_about_saved_code(reference, "Zwei len()", [block + "    assert a != b\n"])
        self.assertIn("schon auf Ungleichheit", confirmed)
        self.assertIn("Funktionskopf", inspect_paste("def test_separate_values():"))

    def test_named_recall_does_not_substitute_a_different_test(self):
        blocks = ["def test_other():\n    assert True\n", "def test_expected():\n    assert True\n"]
        ref = review_reference("Erinerst du dich an test_expected?")
        self.assertEqual(ref, ("recall", "test_expected"))
        self.assertIn("test_expected", reply_about_saved_code(ref, "", blocks))
        self.assertIn("keinen passenden vollständigen", reply_about_saved_code(ref, "", blocks[:1]))
        self.assertIsNone(review_reference("Wie funktionieren Erinnerungen?"))

    def test_code_keywords_do_not_change_topic(self):
        model = DialogModel(corpus(DEMO / "corpus.json")["train"])
        session = DialogSession(model, load_projects(DEMO / "demo_projects.json"))
        self.assertIn("Proof of Possession", session.reply("PoP"))
        self.assertIn("Ausgabe zum Nachschauen", session.reply('print("Challenge Upload")'))
        self.assertEqual(session.topic.name, "PoP")
        self.assertIn("einmalige Aufgabe", session.reply("Was ist die Challenge?"))

    def test_print_question_and_pasted_print_are_different(self):
        model = DialogModel(corpus(DEMO / "corpus.json")["train"])
        session = DialogSession(model, load_projects(DEMO / "demo_projects.json"))
        session.reply("PoP")
        reply = session.reply("Wozu brauche ich print() eigentlich?")
        self.assertIn("zeigt dir einen Wert an", reply)
        self.assertIn("prüft nichts", reply)
        self.assertIn("schlägt der Test fehl", session.reply("Was ist der Unterschied zwischen print und assert?"))
        self.assertIn("Anzahl der Bytes", session.reply("Was macht len()?"))
        self.assertIn("bytes-Objekt", session.reply("Wie benutze ich isinstance?"))
        self.assertIn("Ausgabe zum Nachschauen", session.reply('print("Challenge")'))
        self.assertEqual(session.topic.name, "PoP")

    def test_assertions_on_a_different_variable_do_not_pass(self):
        feedback = inspect_paste(
            'def test_new_random_value():\n'
            '    value = secrets.token_bytes(24)\n'
            '    assert len(other) == 24\n'
            '    assert isinstance(other, bytes)\n'
        )
        self.assertIn("Mir fehlt ein Assert", feedback)
        self.assertIn("noch keinen Assert für den Typ bytes", feedback)
