import os
import unittest
from threading import Lock
from types import SimpleNamespace
from unittest.mock import patch

from mortal_engine import MortalModel, WEIGHTS_PATH
from score_pairs import _REFERENCES, _choices, _make_pair, _reference_events, build_score_pair


def ranking(*entries):
    return [{"q": q, "mjai": {"type": "dahai", "pai": tile}} for tile, q in entries]


class ScorePairSelectionTests(unittest.TestCase):
    def test_compares_global_first_even_if_only_third_in_other_world(self):
        high = ranking(("4m", 0.5), ("N", -0.3), ("8m", -5.0))
        low = ranking(("N", -0.4), ("8m", -4.4), ("4m", -5.4))
        self.assertEqual(_choices((high, low)), ["4m", "N"])

    def test_marginal_and_mixed_type_flips_do_not_become_quizzes(self):
        clear = ranking(("2m", 1.0), ("3m", 0.0))
        self.assertIsNone(_choices((clear, ranking(("3m", 1.0), ("2m", 0.95)))))
        self.assertIsNone(_choices((clear, [{"q": 1.0, "mjai": {"type": "reach"}}, *clear])))


@unittest.skipUnless(os.path.isfile(WEIGHTS_PATH), "requires the installed Mortal-S42 weights")
class ActualScorePairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = MortalModel.get()

    def test_reference_has_identical_observation_except_points_and_independent_answers(self):
        pair = _make_pair(*_reference_events(_REFERENCES[0]), self.model)
        self.assertEqual(set(pair["choices"]), {"4m", "N"})
        high, low = sorted(pair["rounds"], key=lambda r: -r["board"]["scores"][0])
        self.assertEqual(high["acceptable"], ["4m"])
        self.assertEqual(low["acceptable"], ["N"])
        self.assertEqual(high["board"]["scores"], [45000, 12000, 24000, 18000])
        self.assertEqual(low["board"]["scores"], [12000, 45000, 24000, 18000])
        self.assertEqual({**high["board"], "scores": None}, {**low["board"], "scores": None})
        self.assertFalse(set(high["board"]) & {"hands", "hidden_hands", "wall", "tehais", "replay", "kyoku_events"})
        for r in pair["rounds"]:
            self.assertEqual(set(r["reasons"]), set(pair["choices"]))
            self.assertIn("3 向听", r["reasons"]["4m"])
            self.assertIn("2 向听", r["reasons"]["N"])

    def test_empty_pool_serves_either_kind_and_avoids_repeating_last_reference(self):
        bank = SimpleNamespace(model=self.model, lock=Lock(), pool={"all_last": []})
        with patch("score_pairs.random.random", return_value=0.9):
            a, b = build_score_pair(bank), build_score_pair(bank)
        for pair in (a, b):
            self.assertEqual(pair["kind"], "score")
            first, second = pair["rounds"]
            self.assertEqual(first["acceptable"], second["acceptable"])
        self.assertNotEqual(a["rounds"][0]["board"]["human_hand"], b["rounds"][0]["board"]["human_hand"])

    def test_prefers_existing_south_four_without_consuming_pool(self):
        events, seat = _reference_events(_REFERENCES[0])
        snap = {"kyoku_events": events, "pov_seat": seat, "replay": {"seed": 0}}
        bank = SimpleNamespace(model=self.model, lock=Lock(), pool={"all_last": [snap]})
        with patch("score_pairs.random.random", return_value=0.0), patch("score_pairs._reference_events", side_effect=AssertionError):
            pair = build_score_pair(bank)
        self.assertEqual(set(pair["choices"]), {"4m", "N"})
        self.assertIs(bank.pool["all_last"][0], snap)


if __name__ == "__main__":
    unittest.main()
