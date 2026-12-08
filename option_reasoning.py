"""Teaching notes drawn from the player's hand, visible tiles and legal choices."""

from collections import Counter

from board_utils import BAKAZE_MAP, dora_from_marker, sort_tile_key
from call_reasoning import call_progress
from defense_reading import build_defense_reading
from hand_rules import explain_options
from intent_analyzer import count_visible_tiles
from mortal_engine import TILE_CN, mjai_to_deaka
from score_reasoning import add_score_reasoning


def _dora_value(board, pai):
    return board["dora_tiles"].count(mjai_to_deaka(pai)) + int(pai.endswith("r"))


def _call_reason(board, opt, closed):
    kind, pai = opt["mjai_type"], opt.get("pai")
    if kind == "chi":
        names = sorted([pai, *opt["consumed"]], key=sort_tile_key) if pai and opt.get("consumed") else []
        shape = "、".join(TILE_CN[p] for p in names)
        line = f"用这张牌组成{shape}的顺子。" if len(names) == 3 else "吃牌可以直接完成一组顺子。"
    else:
        name = TILE_CN.get(pai, "这张牌")
        line = f"碰{name}可以直接完成一组刻子。"
        wind = BAKAZE_MAP.get(pai)
        roles = []
        if wind and wind == board["seat_winds"][0]:
            roles.append("自风")
        if wind and board["round_label"].startswith(wind):
            roles.append("场风")
        if pai in ("P", "F", "C"):
            roles.append("三元牌")
        if roles:
            line = f"{name}是{'兼'.join(roles)}，碰成刻子就有役牌{len(roles)}番。"
    if closed:
        line += "鸣牌后失去门清，之后无法立直。"
    return line


def _action_notes(board, opt, kinds, reach_tiles, closed):
    kind, pai = opt["mjai_type"], opt.get("pai")
    if kind == "reach":
        return ["立直成立要供出 1000 点，之后通常只能摸切。和牌时有立直役，也有机会中里宝牌。"]
    if kind == "dahai" and pai in reach_tiles:
        return ["同一张牌也可以立直。默听时听口相同，后续仍可换听或改打安全牌。荣和需要另有役。"]
    if kind in ("chi", "pon"):
        return [_call_reason(board, opt, closed)]
    if kind == "ankan":
        text = "暗杠固定一组杠子，可以摸一张岭上牌，并增加杠宝牌指示牌。"
        return [text + (" 暗杠后仍保持门清。" if closed else "")]
    if kind == "daiminkan":
        return ["用手里的三张同牌组成明杠，可以摸岭上牌。新开的杠宝牌对四家都有效。"]
    if kind == "kakan":
        return ["给已碰的刻子补上第四张。加杠有被抢杠的可能，通过后可以摸岭上牌。"]
    if kind == "hora":
        return ["手牌已满足本巡和牌条件，选择和牌即可按当前牌型结算。"]
    if kind == "ryukyoku":
        return ["起手有至少九种不同的幺九牌，可以选择途中流局，直接结束本局。"]
    if kind == "none":
        if "hora" in kinds:
            duration = "立直后见逃，本局余下只能自摸。" if board["riichi_declared"][0] else "见逃后会暂时振听，直到自己下一次摸牌。"
            return ["这一巡可以荣和。" + duration]
        if closed and kinds.intersection({"chi", "pon", "daiminkan"}):
            return ["跳过这次鸣牌能保持门清，手里的牌可以留到下一摸再决定怎么组合。"]
        return ["跳过这张牌，保留现在的手牌组合。"]
    return []


def add_option_reasoning(board, options, kyoku_events=(), pov_seat=0, env=None, *, shown_actions=None):
    """Annotate actions and return the public reads shared by all choices."""
    explain_options(board, options)
    reading = build_defense_reading(board, kyoku_events, pov_seat)
    closed = all(m["type"] == "ankan" for m in board["melds"][0])
    kinds = {opt["mjai_type"] for opt in options}
    reach_tiles = {opt["pai"] for opt in options if opt["mjai_type"] == "reach" and opt.get("pai")}
    followups = call_progress(board, options, env, pov_seat)
    for opt in options:
        kind, pai = opt["mjai_type"], opt.get("pai")
        notes = _action_notes(board, opt, kinds, reach_tiles, closed)
        if opt.get("action_idx") in followups:
            notes.insert(0, followups[opt["action_idx"]])
        if kind in ("chi", "pon", "daiminkan") and pai:
            bonus = _dora_value(board, pai)
            if bonus:
                notes.append(f"鸣进{TILE_CN[pai]}，和牌时这张牌可计 {bonus} 番宝牌。")
        if kind in ("dahai", "reach") and pai:
            base = mjai_to_deaka(pai)
            bonus = _dora_value(board, pai)
            if bonus:
                notes.append(f"打出{TILE_CN[pai]}会让手中少 {bonus} 番宝牌。")
            elif base + "r" in board["human_hand"]:
                notes.append(f"手里还有{TILE_CN[base + 'r']}，切普通{TILE_CN[pai]}可以留下这一番赤宝牌。")
        opt["reasoning"] = notes + opt.get("reasoning", [])
    shown = options if shown_actions is None else [o for o in options if o["action_idx"] in shown_actions]
    add_score_reasoning(board, shown, reading)
    return reading


def _valid_archived_call(opt, hand, board):
    """Older exports kept the offered tile, but sometimes omitted consumed tiles."""
    kind, pai = opt["mjai_type"], opt.get("pai")
    if pai not in TILE_CN or board.get("last_actor") == 0 or (board.get("last_tile") and board["last_tile"] != pai):
        return False
    base = mjai_to_deaka(pai)
    counts = Counter(map(mjai_to_deaka, hand))
    consumed = opt.get("consumed") or []
    if consumed and Counter(consumed) - Counter(hand):
        return False
    if kind in ("pon", "daiminkan"):
        required = 2 if kind == "pon" else 3
        return counts[base] >= required and (
            not consumed or list(map(mjai_to_deaka, consumed)) == [base] * required
        )
    if len(base) != 2 or board.get("last_actor", -1) not in (-1, 3):
        return False
    n, suit = int(base[0]), base[1]
    for start in range(max(1, n - 2), min(7, n) + 1):
        pair = [f"{i}{suit}" for i in range(start, start + 3) if i != n]
        if all(counts[p] for p in pair) and (not consumed or sorted(map(mjai_to_deaka, consumed)) == pair):
            return True
    return False


def archived_puzzle_evidence(board, options):
    """Recalculate old exports using only their public snapshot and original choices."""
    hand = board["human_hand"]
    if not (1 <= len(hand) <= 14) or len(board["discards"]) != 4 or len(board["melds"]) != 4:
        raise ValueError("Incomplete board")
    visible = count_visible_tiles(board)
    if max(visible) > 4:
        raise ValueError("Too many visible copies")
    board = {**board, "dora_tiles": [dora_from_marker(m) for m in board["dora_markers"]]}
    meld_count = len(board["melds"][0])
    options = [
        {k: opt[k] for k in ("action_idx", "mjai_type", "pai", "consumed", "label") if k in opt}
        for opt in options
    ]
    for opt in options:
        if opt["mjai_type"] in ("dahai", "reach") and opt.get("pai"):
            if opt["pai"] not in hand or len(hand) + 3 * meld_count != 14:
                raise ValueError("Discard inconsistent with hand")
        if opt["mjai_type"] in ("chi", "pon", "daiminkan"):
            if len(hand) + 3 * meld_count != 13 or not _valid_archived_call(opt, hand, board):
                raise ValueError("Call inconsistent with hand")
    reading = add_option_reasoning(board, options)
    fields = ("action_idx", "reasoning", "shanten", "ukeire", "ukeire_kinds", "tiles", "comparison", "score_note")
    return {"defense_reading": reading, "options": [{k: opt[k] for k in fields if k in opt} for opt in options]}


def archived_option_evidence(board, options):
    return archived_puzzle_evidence(board, options)["options"]
