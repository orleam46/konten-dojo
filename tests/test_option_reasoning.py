import unittest

from option_reasoning import add_option_reasoning, archived_option_evidence


def public_board(tiles):
    return {
        "human_hand": tiles.split(),
        "round_label": "南2局",
        "seat_winds": ["南", "西", "北", "东"],
        "riichi_declared": [False] * 4,
        "discards": [[], [], [], []],
        "melds": [[], [], [], []],
        "dora_markers": ["3s"],
        "dora_tiles": ["4s"],
    }


def notes(option):
    return " ".join(option["reasoning"])


class OptionReasoningTests(unittest.TestCase):
    def test_genbutsu_tracks_each_declaration_from_rotated_seat(self):
        board = public_board("3m 5mr 6m 1p 2p 3p 4p 5p 6p 7s 8s 9s P P")
        board["riichi_declared"] = [False, True, True, False]
        board["discards"] = [
            [],
            [{"pai": "8m"}],
            [{"pai": "7m"}],
            [{"pai": p} for p in ("3m", "5m", "6m")],
        ]
        # From engine seat 2, engine seats 3 and 0 are 下家 and 对家.
        events = [
            {"type": "dahai", "actor": 1, "pai": "3m"},
            {"type": "reach", "actor": 3},
            {"type": "dahai", "actor": 3, "pai": "8m"},
            {"type": "dahai", "actor": 1, "pai": "5m"},
            {"type": "reach", "actor": 0},
            {"type": "dahai", "actor": 0, "pai": "7m"},
            {"type": "dahai", "actor": 1, "pai": "6m"},
        ]
        options = [{"mjai_type": "dahai", "pai": p} for p in ("3m", "5mr", "6m")]
        events.append({"type": "tsumo", "actor": 2, "pai": "P"})
        reading = add_option_reasoning(board, options, events, pov_seat=2)
        down, across, _ = reading
        self.assertNotEqual(down["tiles"]["3m"]["kind"], "genbutsu")
        self.assertEqual(down["tiles"]["5m"]["kind"], "genbutsu")
        self.assertNotEqual(across["tiles"]["5m"]["kind"], "genbutsu")
        for opponent in (down, across):
            self.assertEqual(opponent["tiles"]["6m"]["kind"], "genbutsu")
        self.assertEqual(reading, add_option_reasoning(board, list(reversed(options)), events, pov_seat=2))

    def test_pon_counts_dragon_and_wind_yaku_and_cost_of_opening(self):
        for honor, expected_roles, han in [
            ("S", ("自风", "场风"), 2),
            ("P", ("三元牌",), 1),
            ("W", (), 0),
        ]:
            with self.subTest(honor=honor):
                board = public_board(f"1m 2m 3m 2p 3p 4p 5s 6s 7s 1s 9s {honor} {honor}")
                board["discards"][2] = [{"pai": honor}]
                pon = {"mjai_type": "pon", "pai": honor, "consumed": [honor, honor]}
                skip = {"mjai_type": "none"}
                add_option_reasoning(board, [pon, skip])
                for role in expected_roles:
                    self.assertIn(role, notes(pon))
                if han:
                    self.assertIn(f"{han}番", notes(pon))
                else:
                    self.assertNotIn("役牌", notes(pon))
                self.assertIn("无法立直", notes(pon))
                self.assertIn("保持门清", notes(skip))

    def test_preexisting_ankan_and_pon_have_different_closed_status(self):
        for meld_type, still_closed in [("ankan", True), ("pon", False)]:
            with self.subTest(meld=meld_type):
                board = public_board("1m 2m 3m 2p 3p 4p 5s 6s P P")
                board["melds"][0].append({"type": meld_type, "tiles": ["9m"] * (4 if still_closed else 3)})
                board["discards"][2] = [{"pai": "P"}]
                pon = {"mjai_type": "pon", "pai": "P", "consumed": ["P", "P"]}
                skip = {"mjai_type": "none"}
                add_option_reasoning(board, [pon, skip])
                self.assertEqual(still_closed, "无法立直" in notes(pon))
                self.assertEqual(still_closed, "保持门清" in notes(skip))

    def test_riichi_and_dama_match_waits_but_explain_different_consequences(self):
        board = public_board("1m 2m 3m 4m 9m 4p 5p 6p 2s 3s 4s 6s 7s 8s")
        reach = {"mjai_type": "reach", "pai": "9m"}
        dama = {"mjai_type": "dahai", "pai": "9m"}
        add_option_reasoning(board, [reach, dama])
        self.assertEqual(reach["shanten"], 0)
        self.assertEqual(reach["tiles"], dama["tiles"])
        self.assertEqual({t["pai"]: t["rem"] for t in dama["tiles"]}, {"1m": 3, "4m": 3})
        self.assertIn("1000", notes(reach))
        self.assertIn("换听", notes(dama))
        self.assertIn("役", notes(dama))

    def test_archive_recalculates_from_visible_tiles(self):
        board = public_board("1m 2m 3m 4m 9m 4p 5p 6p 2s 3s 4s 6s 7s 8s")
        board["discards"][1] = [{"pai": "1m"}]
        opt = {"action_idx": 8, "mjai_type": "dahai", "pai": "9m", "ukeire": 99}
        result, = archived_option_evidence(board, [opt])
        self.assertEqual(result["action_idx"], 8)
        self.assertEqual(result["ukeire"], 5)
        self.assertTrue(result["reasoning"])

    def test_pon_claims_both_red_and_indicator_dora(self):
        board = public_board("1m 2m 3m 2p 3p 4p 5s 5s 7s 1s 9s E E")
        board.update(dora_markers=["4s"], dora_tiles=["5s"])
        pon = {"mjai_type": "pon", "pai": "5sr", "consumed": ["5s", "5s"]}
        add_option_reasoning(board, [pon, {"mjai_type": "none"}])
        self.assertIn("2 番宝牌", notes(pon))

    def test_archive_rejects_impossible_visible_counts_and_absent_discard(self):
        board = public_board("1m 2m 3m 4m 9m 4p 5p 6p 2s 3s 4s 6s 7s 8s")
        with self.assertRaises(ValueError):
            archived_option_evidence(board, [{"mjai_type": "dahai", "pai": "9p"}])
        board["discards"][1] = [{"pai": "9m"} for _ in range(4)]
        with self.assertRaises(ValueError):
            archived_option_evidence(board, [{"mjai_type": "dahai", "pai": "9m"}])

    def test_archive_pon_requires_a_pair_even_if_consumed_is_missing(self):
        board = public_board("2m 4m 5m 7m 2p 3p 4p 2s 3s 4s E E 9s")
        board.update(last_tile="9s", last_actor=3)
        with self.assertRaises(ValueError):
            archived_option_evidence(board, [{"action_idx": 41, "mjai_type": "pon", "pai": "9s"}])
        board.update(last_tile="E")
        result, = archived_option_evidence(board, [{"action_idx": 41, "mjai_type": "pon", "pai": "E"}])
        self.assertTrue(result["reasoning"])


if __name__ == "__main__":
    unittest.main()
