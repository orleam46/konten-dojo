import unittest

import riichienv

from hand_rules import explain_options
from mortal_engine import tile136_to_mjai


def public_board(hand):
    return {
        "human_hand": [tile136_to_mjai(t) for t in riichienv.parse_hand(hand)[0]],
        "discards": [[], [], [], []],
        "melds": [[], [], [], []],
        "dora_markers": [],
    }


def explain(board, *discards):
    opts = [{"mjai_type": "dahai", "pai": p} for p in discards]
    explain_options(board, opts)
    return opts


class DiscardRuleTests(unittest.TestCase):
    def test_four_consecutive_tiles_can_wait_at_either_end_for_the_pair(self):
        wide, narrow = explain(public_board("12349m456p234678s"), "9m", "4m")
        self.assertEqual(wide["tiles"], [{"pai": "1m", "rem": 3}, {"pai": "4m", "rem": 3}])
        self.assertEqual(narrow["tiles"], [{"pai": "9m", "rem": 3}])
        self.assertIn("延单骑", wide["reasoning"][0])
        self.assertEqual(wide["comparison"]["pai"], "4m")
        self.assertIn("只有切四万能接九万", wide["comparison"]["text"])

    def test_called_away_discard_still_causes_furiten_on_a_dead_wait(self):
        board = public_board("12349m456p234678s")
        board["discards"][0] = [{"pai": "1m", "called": True}]
        board["melds"][1] = [{"tiles": ["1m"] * 3}]
        board["dora_markers"] = ["4m"]
        result, = explain(board, "9m")
        self.assertEqual(result["tiles"], [{"pai": "4m", "rem": 2}])
        self.assertIn("自己的弃牌里有一万", " ".join(result["reasoning"]))

    def test_this_discard_can_also_create_furiten(self):
        result, = explain(public_board("12344m456p234678s"), "4m")
        self.assertEqual(result["ukeire"], 5)
        self.assertIn("自己的弃牌里有四万", " ".join(result["reasoning"]))

    def test_open_hand_and_witness_for_two_sided_shape(self):
        board = public_board("123456m23p11z9s")
        board["melds"][0] = [{"tiles": ["5s"] * 3}]
        wide, slow = explain(board, "9s", "2p")
        self.assertEqual((wide["shanten"], wide["ukeire"], slow["shanten"]), (0, 8, 1))
        self.assertIn("二筒、三筒的两面", wide["reasoning"][0])

    def test_tied_efficiency_can_leave_a_suited_tile_room_to_grow(self):
        board = public_board("4m447p2457789s277z")
        south, seven = explain(board, "S", "7p")
        self.assertEqual(south["tiles"], seven["tiles"])
        self.assertIn("摸六筒或八筒搭成两面", south["reasoning"][0])
        board["discards"][1] = [{"pai": "5p"}] * 4
        south, seven = explain(board, "S", "7p")
        self.assertIn("摸八筒搭成两面", south["reasoning"][0])

    def test_special_hand_distances(self):
        pairs, = explain(public_board("1122m3344p5566s7z9s"), "9s")
        self.assertEqual(pairs["tiles"], [{"pai": "C", "rem": 3}])
        self.assertIn("七对子", pairs["reasoning"][0])
        quad, = explain(public_board("1111m22p33s445566z"), "1m")
        self.assertEqual(quad["shanten"], 1)
        self.assertIn("6 种对子", quad["reasoning"][0])
        orphans, = explain(public_board("19m19p19s1234567z5s"), "5s")
        self.assertEqual((orphans["shanten"], orphans["ukeire_kinds"], orphans["ukeire"]), (0, 13, 39))
        self.assertIn("国士无双", orphans["reasoning"][0])

    def test_red_and_normal_five_share_structural_efficiency(self):
        board = public_board("05m123p123s456s111z")
        first, red = explain(board, "5m", "5mr")
        self.assertEqual(first["tiles"], red["tiles"])
        self.assertEqual(first["tiles"], [{"pai": "5m", "rem": 2}])
        self.assertIn("相同", first["comparison"]["text"])

    def test_ranked_actions_without_a_concrete_discard_are_untouched(self):
        board = public_board("12349m456p234678s")
        actions = [{"mjai_type": "pon", "pai": "4m"}, {"mjai_type": "reach"}, {"mjai_type": "dahai", "pai": "E"}]
        before = [o.copy() for o in actions]
        explain_options(board, actions)
        self.assertEqual(actions, before)


if __name__ == "__main__":
    unittest.main()
