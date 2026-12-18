import unittest

from experiments.rika_char.piece_demo import PieceModel, PieceTokenizer, merge


class PieceModelTests(unittest.TestCase):
    def test_merge_is_nonoverlapping(self):
        self.assertEqual(merge(tuple("aaa"), ("a", "a")), ("aa", "a"))

    def test_stable_merges_do_not_cross_word_boundaries(self):
        tokenizer = PieceTokenizer({"one": "ab ab cd cd"}, 4)
        self.assertEqual(tokenizer.merges, [("a", "b"), ("c", "d")])
        self.assertEqual(tokenizer.encode("ab cd!"), ["ab", " ", "cd", "!"])

    def test_new_words_split_without_losing_characters(self):
        tokenizer = PieceTokenizer({"one": "Rechnung Rechnung Wasser Wasser"}, 10)
        value = "Rechnungswasser, Öl! 🧪"
        self.assertGreater(len(tokenizer.encode(value)), 1)
        self.assertEqual("".join(tokenizer.encode(value)), value)

    def test_fit_and_seed_with_unseen_prefix(self):
        model = PieceModel(3)
        model.fit({"one": "ab ab ab ab ab ab"}, merges=2)
        args = dict(length=5, seed=7, temperature=0.7)
        first = model.sample("Öl", **args)
        self.assertEqual(first, model.sample("Öl", **args))
        self.assertTrue(set(first) <= set("ab "))
        self.assertNotIn("Ö", model.ids)
        self.assertIn("b", model.ids)
        self.assertAlmostEqual(sum(model.probability(t, ()) for t in model.vocab), 1.0)
