"""Explain the immediate, legal follow-up discard after a successful chi or pon."""

import riichienv

from intent_analyzer import compute_discard_ukeire, count_visible_tiles
from mortal_engine import TILE_CN, mjai_to_deaka, tile136_to_mjai


_CALLS = {"chi": riichienv.ActionType.CHI, "pon": riichienv.ActionType.PON}


def _after_call(env, seat, opt):
    trial = env.clone()
    responses = {}
    for actor, obs in trial.get_observations().items():
        legal = obs.legal_actions()
        if not legal:
            continue
        if actor == seat:
            consumed = sorted(opt.get("consumed") or ())
            action = next((
                a for a in legal if a.action_type == _CALLS[opt["mjai_type"]]
                and tile136_to_mjai(a.tile) == opt.get("pai")
                and sorted(tile136_to_mjai(t) for t in a.consume_tiles) == consumed
            ), None)
        else:
            action = next((a for a in legal if a.action_type == riichienv.ActionType.PASS), None)
        if action is None:
            return None
        responses[actor] = action
    if seat not in responses:
        return None
    after = trial.step(responses).get(seat)
    if after is None:
        return None
    discards = dict.fromkeys(tile136_to_mjai(a.tile) for a in after.legal_actions()
                             if a.action_type == riichienv.ActionType.DISCARD)
    if not discards:
        return None
    return {"human_hand": [tile136_to_mjai(t) for t in trial.hands[seat]]}, discards


def _best_discard(hand, discards, visible, dora_tiles):
    candidates = []
    for tile in discards:
        info = compute_discard_ukeire(hand, tile, visible=visible)
        bonus = dora_tiles.count(mjai_to_deaka(tile)) + int(tile.endswith("r"))
        candidates.append((info["shanten"], -info["ukeire"], bonus, tile))
    shanten, _, _, tile = min(candidates)
    return shanten, tile


def call_progress(board, options, env, pov_seat):
    """Return notes by action index for a call/pass choice, using only own/public tiles."""
    calls = [o for o in options if o.get("mjai_type") in _CALLS]
    skip = next((o for o in options if o.get("mjai_type") == "none"), None)
    if not calls or skip is None or env is None:
        return {}
    own_hand = env.hands[pov_seat]
    if sorted(tile136_to_mjai(t) for t in own_hand) != sorted(board["human_hand"]):
        return {}
    original = int(riichienv.calculate_shanten(own_hand))
    initial_text = "听牌" if original == 0 else f"{original} 向听"
    # Claiming a discard moves three already visible tiles into the open meld.
    visible = count_visible_tiles(board)
    result = {}
    for opt in calls:
        followup = _after_call(env, pov_seat, opt)
        if followup is None:
            continue
        hand, discards = followup
        best, tile = _best_discard(hand, discards, visible, board.get("dora_tiles", []))
        call_name = "吃" if opt["mjai_type"] == "chi" else "碰"
        example = f"{call_name}牌成立后还要舍牌，例如切{TILE_CN[tile]}。"
        if best == original:
            comparison = f"即使选择向听数最低的切法，也与跳过一样，都是{initial_text}。"
        else:
            outcome = "可以听牌" if best == 0 else f"可做到 {best} 向听"
            comparison = f"这样{outcome}，跳过则是{initial_text}。"
        result[opt["action_idx"]] = example + comparison
    if result:
        result[skip["action_idx"]] = f"跳过保留现有手牌，当前是{initial_text}。"
    return result
