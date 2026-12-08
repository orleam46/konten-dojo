import copy
import unittest

from defense_reading import CONFIRMED_SAFE_KINDS, build_defense_reading


def board():
    return {"human_hand": [], "discards": [[], [], [], []], "melds": [[], [], [], []],
            "dora_markers": [], "riichi_declared": [False] * 4,
            "round_label": "东1局", "seat_winds": ["北", "东", "南", "西"]}


def river(*tiles):
    return [{"pai": p} for p in tiles]


def discard(seat, tile):
    return {"type": "dahai", "actor": seat, "pai": tile}


class DefenseReadingTests(unittest.TestCase):
    def test_seat_specific_declarations_use_original_called_tile(self):
        b = board()
        b["riichi_declared"][1:3] = [True, True]
        b["discards"][1] = [{"pai": "2s", "called": True}, {"pai": "8s", "riichi": True}]
        b["discards"][2] = river("9m")
        # Engine seat 2 is the player, 3 is 下家 and 0 is 对家.
        events = [discard(0, "3p"), discard(1, "F"), {"type": "reach", "actor": 3}, discard(3, "2s"),
                  {"type": "pon", "actor": 2}, discard(2, "1p"), discard(1, "5mr"),
                  {"type": "reach", "actor": 0}, discard(0, "9m"), discard(1, "C"),
                  {"type": "tsumo", "actor": 2}]
        # Match the actual two discards of engine seat 0 in the rotated river.
        b["discards"][2] = river("3p", "9m")
        down, across, _ = build_defense_reading(b, events, 2)
        self.assertEqual(down["summary"], "第1打二索立直")
        self.assertEqual(across["summary"], "第2打九万立直")
        self.assertIn(0, down["river_indices"])
        self.assertNotEqual(down["tiles"]["F"]["kind"], "genbutsu")
        self.assertEqual(down["tiles"]["5m"]["label"], "立直后通牌")
        self.assertNotEqual(across["tiles"]["5m"]["kind"], "genbutsu")
        self.assertTrue(all(x["tiles"]["C"]["kind"] == "genbutsu" for x in (down, across)))

    def test_temporary_pass_requires_completed_discard_and_expires(self):
        b = board()
        events = [discard(2, "5pr")]
        self.assertNotEqual(build_defense_reading(b, events)[0]["tiles"]["5p"]["kind"], "genbutsu")
        events.append({"type": "tsumo", "actor": 0})
        self.assertEqual(build_defense_reading(b, events)[0]["tiles"]["5p"]["label"], "同巡通牌")
        for action in ("tsumo", "pon"):
            data = build_defense_reading(b, events + [{"type": action, "actor": 1}])
            self.assertNotEqual(data[0]["tiles"]["5p"]["kind"], "genbutsu")
        # The opponent's own past discard always stays safe, even before riichi.
        b["discards"][1] = [{"pai": "5p", "called": True}]
        self.assertEqual(build_defense_reading(b)[0]["tiles"]["5p"]["kind"], "genbutsu")

    def test_old_snapshot_avoids_cross_seat_chronology(self):
        b = board()
        b["riichi_declared"][1] = True
        b["discards"][1] = [{"pai": "8s", "riichi": True}]
        b["discards"][2] = river("2s", "9m")
        down = build_defense_reading(b)[0]
        self.assertIn("横置", down["summary"])
        self.assertIn("跨家", " ".join(down["evidence"]))
        self.assertNotEqual(down["tiles"]["2s"]["kind"], "genbutsu")
        self.assertEqual(down["tiles"]["8s"]["kind"], "genbutsu")

    def test_each_two_sided_direction_needs_its_own_anchor(self):
        b = board()
        b["discards"][1] = river("1m", "6m")
        tiles = build_defense_reading(b)[0]["tiles"]
        self.assertEqual(tiles["4m"]["kind"], "half_suji")
        self.assertIn("五万、六万的两面仍可成立", tiles["4m"]["detail"])
        self.assertEqual(tiles["3m"]["kind"], "suji")
        self.assertIn("边张", tiles["3m"]["detail"])
        b["discards"][1].append({"pai": "7m"})
        self.assertEqual(build_defense_reading(b)[0]["tiles"]["4m"]["kind"], "suji")

    def test_walls_count_private_hand_markers_and_called_discard_once(self):
        b = board()
        b["discards"][3] = [{"pai": "2m", "called": True}]
        b["melds"][2] = [{"type": "pon", "tiles": ["2m"] * 3}]
        thin = build_defense_reading(b)[0]["tiles"]["1m"]
        self.assertEqual(thin["kind"], "thin_wall")
        self.assertIn("剩下一枚", thin["detail"])
        for zone in ("human_hand", "dora_markers"):
            b[zone] = ["2m"]
            active = build_defense_reading(b)[0]["tiles"]
            self.assertEqual(active["1m"]["kind"], "wall")
            self.assertIn("一侧", active["4m"]["label"])
            b[zone] = []
        b["human_hand"] = ["2m"]
        b["discards"][1] = river("7m")
        self.assertEqual(build_defense_reading(b)[0]["tiles"]["4m"]["label"], "筋与壁")

    def test_honor_single_and_pair_waits_and_kokushi_exception(self):
        b = board()
        b["human_hand"] = ["P", "P"]
        b["discards"][2] = river("P")
        tile = build_defense_reading(b)[0]["tiles"]["P"]
        self.assertIn("未见 1 枚", tile["detail"])
        self.assertIn("双碰所需的对子已排除", tile["detail"])
        b["dora_markers"] = ["P"]
        tiles = build_defense_reading(b)[0]["tiles"]
        self.assertIn("普通单骑和双碰都已排除", tiles["P"]["detail"])
        self.assertIn("国士", tiles["P"]["detail"])
        self.assertNotIn(tiles["P"]["kind"], CONFIRMED_SAFE_KINDS)
        b["melds"][1] = [{"type": "ankan", "tiles": ["4s"] * 4}]
        self.assertEqual(build_defense_reading(b)[0]["tiles"]["P"]["kind"], "no_wait")
        b["melds"][1] = []
        b["human_hand"] += ["1s"] * 4
        self.assertEqual(build_defense_reading(b)[0]["tiles"]["P"]["kind"], "no_wait")

    def test_suited_tile_requires_every_possible_wait_to_be_excluded(self):
        b = board()
        b["human_hand"] = ["4m"] * 4 + ["5m"] * 3 + ["5mr"] + ["6m"] * 4
        self.assertEqual(build_defense_reading(b)[0]["tiles"]["5m"]["kind"], "no_wait")
        b["human_hand"].pop()  # A 6-7 double-sided wait is still possible.
        self.assertNotIn(build_defense_reading(b)[0]["tiles"]["5m"]["kind"], CONFIRMED_SAFE_KINDS)
        b["human_hand"] = ["1p"] * 4 + ["2p"] * 4
        self.assertNotIn(build_defense_reading(b)[0]["tiles"]["1p"]["kind"], CONFIRMED_SAFE_KINDS)
        b["human_hand"] += ["N"] * 4
        self.assertEqual(build_defense_reading(b)[0]["tiles"]["1p"]["kind"], "no_wait")

    def test_visible_hand_routes_and_highlights(self):
        b = board()
        b["melds"][1] = [{"type": "pon", "tiles": ["E"] * 3},
                         {"type": "chi", "tiles": ["2s", "3s", "4s"]},
                         {"type": "pon", "tiles": ["7s"] * 3}]
        b["discards"][1] = river("3m", "4p", "5p", "1m")
        down = build_defense_reading(b)[0]
        evidence = "".join(down["evidence"])
        self.assertIn("2 番役牌", evidence)
        self.assertIn("碰东", down["summary"])
        self.assertIn("索子染手", down["summary"])
        self.assertIn("排除清一色", evidence)
        self.assertEqual(down["river_indices"], [0, 1, 2, 3])
        self.assertEqual(down["meld_indices"], [0, 1, 2])
        b["melds"][1].append({"type": "pon", "tiles": ["2p"] * 3})
        down = build_defense_reading(b)[0]
        self.assertIn("排除混一色和清一色", "".join(down["evidence"]))
        self.assertIn("只能单骑", down["summary"])
        self.assertNotIn("两面", down["tiles"]["4s"]["detail"])
        self.assertNotIn(down["tiles"]["4s"]["kind"], CONFIRMED_SAFE_KINDS)
        b["human_hand"] = ["4s"] * 3
        self.assertEqual(build_defense_reading(b)[0]["tiles"]["4s"]["kind"], "no_wait")

    def test_contract_and_hidden_data_independence(self):
        b = board()
        no_scores = build_defense_reading(b)
        hidden = copy.deepcopy(b)
        hidden.update({"hidden_hands": {"下家": ["5m"] * 3}, "hands": [["1m"]] * 4, "wall": ["9p"] * 4})
        self.assertEqual(no_scores, build_defense_reading(hidden, [{"type": "tsumo", "actor": 1, "pai": "P"}]))
        self.assertEqual([o["seat"] for o in no_scores], [1, 2, 3])
        self.assertTrue(all(len(o["tiles"]) == 34 and "5mr" not in o["tiles"] for o in no_scores))


if __name__ == "__main__":
    unittest.main()
