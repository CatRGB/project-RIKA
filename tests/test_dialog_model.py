from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from rika_core.dialog_cli import corpus
from rika_core.dialog_model import DialogModel, FALLBACK


class DialogModelTests(unittest.TestCase):
    def setUp(self):
        self.examples = [
            {"prompt": "Guten Morgen", "intent": "greeting", "reply": "Guten Morgen!"},
            {"prompt": "Hallo Rika", "intent": "greeting", "reply": "Hallo!"},
            {"prompt": "Hilf mir beim Planen", "intent": "planning", "reply": "Was ist dein Ziel?"},
            {"prompt": "Entwirf einen Projektplan", "intent": "planning", "reply": "Bis wann?"},
        ]

    def test_learns_an_example_without_exact_match(self):
        result = DialogModel(self.examples).reply("Guten Morgen!")
        self.assertEqual((result.intent, result.text), ("greeting", "Guten Morgen!"))

    def test_defers_unknown_and_rejects_bad_input(self):
        model = DialogModel(self.examples)
        self.assertEqual(model.reply("Wetter Zürich").text, FALLBACK)
        self.assertEqual(model.reply("").intent, "unknown")
        with self.assertRaises(ValueError):
            model.reply("x" * 513)
        with self.assertRaises(ValueError):
            model.reply("x\x1b")

    def test_checkpoint_roundtrip_and_bad_format(self):
        model = DialogModel(self.examples)
        with TemporaryDirectory() as d:
            path = Path(d, "model.json")
            model.save(path)
            saved = json.loads(path.read_text())
            self.assertNotIn("examples", saved)
            loaded = DialogModel.load(path)
            for prompt in ("Guten Morgen", "Hilf mir beim Planen", "Wetter Zürich"):
                self.assertEqual(model.reply(prompt), loaded.reply(prompt))
            saved["format"] = "invalid"
            path.write_text(json.dumps(saved))
            with self.assertRaises(ValueError):
                DialogModel.load(path)

    def test_name_is_an_address_and_does_not_mask_unknown_requests(self):
        model = DialogModel(self.examples + [
            {"prompt": "Rika", "intent": "address", "reply": "Ich bin da."},
            {"prompt": "Bist du da", "intent": "address", "reply": "Ich bin da."},
        ])
        self.assertEqual(model.reply("Rika?").intent, "address")
        self.assertEqual(model.reply("RIKA, guten Morgen!").intent, "greeting")
        self.assertEqual(model.reply("Rika, lösche den ganzen Ordner.").intent, "unknown")

    def test_corpus_rejects_overlap(self):
        with TemporaryDirectory() as d:
            path = Path(d, "corpus.json")
            path.write_text(json.dumps({"train": self.examples,
                                        "dev": [{"prompt": "Hallo RIKA!!", "intent": "greeting"}],
                                        "test": [{"prompt": "Unbekannt", "intent": "unknown"}]}))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                corpus(path)
