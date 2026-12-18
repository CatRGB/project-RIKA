import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rika_core.local_model import Completion, FORMAT, LocalLanguageModel, ModelFormatError
from rika_core.model_cli import training_texts


class LocalModelTests(unittest.TestCase):
    def setUp(self):
        self.model = LocalLanguageModel.train({"x": "Das Boot.", "y": "Das Brot."}, order=3)

    def test_roundtrip_preserves_generation_and_scoring(self):
        kwargs = dict(max_new_tokens=25, seed=17, temperature=0.7)
        with TemporaryDirectory() as d:
            path = Path(d, "model.json")
            self.model.save(path)
            restored = LocalLanguageModel.load(path)
            self.assertEqual(self.model.complete("Das ", **kwargs), restored.complete("Das ", **kwargs))
            self.assertEqual(self.model.measure({"a": "Der Hund."}), restored.measure({"a": "Der Hund."}))
            self.assertEqual(json.loads(path.read_text())["format"], FORMAT)

    def test_end_and_length_are_distinct(self):
        model = LocalLanguageModel.train({"x": "AB"}, order=2, merges=0)
        self.assertEqual(model.complete("AB", seed=1, temperature=0.05), Completion("", "end", 0))
        got = model.complete("", max_new_tokens=1, seed=1, temperature=0.05)
        self.assertEqual(got, Completion("A", "length", 1))

    def test_prompt_bounds(self):
        for prompt, options in [
            ("a" * 2049, {}), ("a\x1b", {}), ("abc", {"temperature": float("nan")}),
            ("abc", {"max_new_tokens": 129}), ("abc", {"max_new_tokens": 0}),
        ]:
            with self.subTest(prompt=prompt[:5], options=options):
                with self.assertRaises(ValueError):
                    self.model.complete(prompt, **options)

    def test_rejects_bad_checkpoint(self):
        with TemporaryDirectory() as d:
            path = Path(d, "model.json")
            self.model.save(path)
            raw = json.loads(path.read_text())
            for key, value in [("format", "v2"), ("order", 99), ("merges", [["x", "bad"]]),
                               ("counts", [[[], [[0, -1]]]])]:
                with self.subTest(key=key):
                    path.write_text(json.dumps({**raw, key: value}))
                    with self.assertRaises(ModelFormatError):
                        LocalLanguageModel.load(path)

    def test_reader_uses_only_training_documents(self):
        with TemporaryDirectory() as d:
            path = Path(d, "corpus.json")
            path.write_text(json.dumps({"train": [{"id": "a", "text": " Hallo "}],
                                        "test": [{"id": "b", "text": "Kein Training"}]}))
            self.assertEqual(training_texts(path), {"a": "Hallo"})
