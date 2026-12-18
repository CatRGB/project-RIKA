import tempfile
import unittest
from pathlib import Path

from experiments.rika_char.benchmark import BOS, UNK, CharacterModel, load_corpus, run_one


class CharacterBenchmarkTests(unittest.TestCase):
    def test_probabilities_are_normalized_even_for_unseen_context(self):
        for order in range(4):
            model = CharacterModel(order)
            model.fit({"a": "ababa", "b": "cd"})
            for context in [(BOS,) * order, (ord("a"),), (UNK,) * order]:
                probs = [model.probability(token, context) for token in model.vocab]
                self.assertAlmostEqual(sum(probs), 1.0)
                self.assertTrue(all(0 < p <= 1 for p in probs))

    def test_documents_reset_context_and_test_vocabulary_is_not_learned(self):
        model = CharacterModel(3)
        model.fit({"a": "ababa", "b": "cd"})
        self.assertEqual(model.tables[(ord("b"), ord("a"))][1][ord("c")], 0)
        self.assertNotIn((ord("b"), ord("a"), ord("c")), model.tables)
        bits, characters, unknown = model.score({"x": "ç", "y": "ç"})
        self.assertEqual(bits["x"], bits["y"])
        self.assertEqual((characters, unknown), (2, 2))
        self.assertNotIn(ord("ç"), model.vocab)

    def test_repeated_pattern_benefits_from_context(self):
        train, test = {"training": "ab" * 60}, {"test": "ab" * 12}
        self.assertLess(run_one(1, train, test, 2).bpc, run_one(0, train, test, 2).bpc)

    def test_exact_duplicate_text_across_splits_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "corpus.json")
            path.write_text('{"train":[{"id":"a","text":"same"}],'
                            '"test":[{"id":"b","text":"same"}]}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                load_corpus(path)
