import unittest

from experiments.rika_char.benchmark import CharacterModel
from experiments.rika_char.generate import continue_text


class CharacterSamplingTests(unittest.TestCase):
    def setUp(self):
        self.model = CharacterModel(3)
        self.model.fit({"a": "ababa", "b": "abcd", "c": "ab\t"})

    def test_seed_and_length_with_unknown_prefix(self):
        args = dict(length=48, seed=7, temperature=0.7)
        first = continue_text(self.model, "🚲", **args)
        self.assertEqual(first, continue_text(self.model, "🚲", **args))
        self.assertEqual(len(first), 48)
        self.assertTrue(set(first) <= set("abcd"))

    def test_zero_temperature_and_non_finite_rejected(self):
        for temperature in (0, -0.5, float("inf"), float("nan")):
            with self.subTest(temperature=temperature):
                with self.assertRaises(ValueError):
                    continue_text(self.model, "", length=5, seed=7, temperature=temperature)

    def test_prefix_conditions_the_first_character(self):
        model = CharacterModel(1)
        model.fit({"a": "ab" * 100})
        self.assertEqual(continue_text(model, "a", length=1, seed=1, temperature=0.01), "b")
        self.assertEqual(continue_text(model, "b", length=1, seed=1, temperature=0.01), "a")

    def test_unigram_can_generate(self):
        model = CharacterModel(0)
        model.fit({"a": "x"})
        self.assertEqual(continue_text(model, "abc", length=4, seed=1, temperature=0.7), "xxxx")
