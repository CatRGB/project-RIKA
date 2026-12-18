import unittest

from experiments.rika_char.word_demo import WordModel, append_tokens, tokenize


class WordModelTests(unittest.TestCase):
    def setUp(self):
        self.model = WordModel(2)
        self.model.fit({"a": "Morgen kommt der Zug.", "b": "Heute kommt der Bus."})

    def test_seed_and_training_vocabulary(self):
        args = dict(length=20, seed=7, temperature=0.7)
        first = self.model.continue_tokens("Blechnunglass", **args)
        self.assertEqual(len(first), 20)
        self.assertEqual(first, self.model.continue_tokens("Blechnunglass", **args))
        self.assertTrue(set(first) <= set(self.model.words))
        self.assertNotIn("Blechnunglass", self.model.ids)

    def test_word_context_affects_the_next_draw(self):
        choices = self.model.continue_tokens("Morgen kommt", length=1, seed=7, temperature=0.05)
        self.assertEqual(choices, ["der"])

    def test_token_spacing_and_unicode(self):
        self.assertEqual(tokenize("Grüße, Öl-Test!"), ["Grüße", ",", "Öl-Test", "!"])
        self.assertEqual(append_tokens("Morgen ", ["kommt", "er", ".", "Heute"]), "Morgen kommt er. Heute")
        self.assertEqual(append_tokens("Morgen ", [",", "vielleicht", "."]), "Morgen, vielleicht.")

    def test_oov_measurement_excludes_punctuation(self):
        self.assertEqual(self.model.unseen_words({"held-out": "Morgen kommt Regen!"}), (1, 3))
