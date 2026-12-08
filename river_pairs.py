"""Two legal discard decisions where one opponent discard reverses tile efficiency."""

from itertools import combinations
import random
import uuid

import riichienv

from board_utils import reconstruct_kyoku_state, rotate_kyoku_state
from intent_analyzer import compute_discard_ukeire, count_visible_tiles
from mortal_engine import TILE_CN, TILE_NAMES_37, mjai_to_deaka, tile136_to_mjai


# Ordinary starting deals with verified one-shanten contrasts. Only seeds
# are stored: both legal action paths and their answers are rebuilt each time.
_FALLBACK_SEEDS = (1659, 2031, 2150, 2467, 3320, 3946, 4204, 4981, 5819, 6586, 6974, 7219)


def _next_decision(env, actor, discard):
    """Take the legal discard on a cloned wall and let every responder pass."""
    branch = env.clone()
    observations = branch.step({actor: discard})
    seat = (actor + 1) % 4
    # Some env versions collect all reactions together, others split the seats.
    for _ in range(4):
        if seat in observations:
            cuts = [a for a in observations[seat].legal_actions()
                    if a.action_type == riichienv.ActionType.DISCARD]
            if cuts:
                board = rotate_kyoku_state(reconstruct_kyoku_state(branch.mjai_log), seat)
                return board, sorted({tile136_to_mjai(a.tile) for a in cuts})
        passes = {s: next((a for a in obs.legal_actions() if a.action_type == riichienv.ActionType.PASS), None)
                  for s, obs in observations.items()}
        if not passes or any(a is None for a in passes.values()):
            return None
        observations = branch.step(passes)
    return None


def _pick_contrast(metrics, upper_choices, rng):
    # Before the upper discard is exposed, both lines must have the same
    # count. Each branch then subtracts one tile from exactly one line.
    eligible = []
    best_shanten = min(m["shanten"] for m in metrics.values())
    if best_shanten > 2:
        return None
    hand_cuts = [p for p, m in metrics.items() if m["shanten"] == best_shanten]
    for a, b in combinations(hand_cuts, 2):
        left, right = metrics[a], metrics[b]
        if left["ukeire"] != right["ukeire"]:
            continue
        left_tiles = {t["pai"] for t in left["tiles"]}
        right_tiles = {t["pai"] for t in right["tiles"]}
        left_clues = sorted((left_tiles - right_tiles) & upper_choices)
        right_clues = sorted((right_tiles - left_tiles) & upper_choices)
        if left_clues and right_clues:
            eligible.append((left["ukeire"], a, b, left_clues, right_clues))
    if not eligible:
        return None
    widest = max(row[0] for row in eligible)
    _, a, b, left_clues, right_clues = rng.choice([row for row in eligible if row[0] == widest])
    return [a, b], [rng.choice(left_clues), rng.choice(right_clues)]


def _pair_from_seed(seed, rng):
    env = riichienv.RiichiEnv(game_mode="4p-red-east", seed=seed)
    observations = env.reset()
    actor = next(iter(observations))
    # Both branches use a hand discard, so the tsumogiri flag gives no extra cue.
    actions = {}
    for action in observations[actor].legal_actions():
        if action.action_type == riichienv.ActionType.DISCARD and action.tile != env.drawn_tile:
            actions.setdefault(mjai_to_deaka(tile136_to_mjai(action.tile)), action)
    if len(actions) < 2:
        return None
    probe_tile = next(iter(actions))
    probe = _next_decision(env, actor, actions[probe_tile])
    if not probe:
        return None
    board, legal = probe
    # Enumerate structural improvements once, using only the common visible
    # tiles. Final scores always come from the two actual replay branches.
    common = count_visible_tiles(board)
    common[TILE_NAMES_37.index(probe_tile)] -= 1
    metrics = {cut: compute_discard_ukeire(board, cut, include_tiles=True, visible=common) for cut in legal}
    pair = _pick_contrast(metrics, set(actions), rng)
    if not pair:
        return None
    choices, clues = pair
    rounds = []
    shanten = metrics[choices[0]]["shanten"]
    distance = "听牌" if shanten == 0 else f"{shanten} 向听"
    for i, clue in enumerate(clues):
        branch = probe if clue == probe_tile else _next_decision(env, actor, actions[clue])
        if not branch:
            return None
        snapshot, legal_after = branch
        if snapshot["human_hand"] != board["human_hand"] or legal != legal_after:
            return None
        visible = count_visible_tiles(snapshot)
        results = [compute_discard_ukeire(snapshot, cut, visible=visible) for cut in choices]
        winner = 1 - i
        if results[winner]["ukeire"] <= results[i]["ukeire"]:
            return None
        reasons = {}
        for j, cut in enumerate(choices):
            useful = clues[j]
            unseen = 4 - visible[TILE_NAMES_37.index(useful)]
            other = choices[1 - j]
            reasons[cut] = (f"切{TILE_CN[cut]}后为{distance}，有 {results[j]['ukeire']} 枚未见有效牌，"
                            f"切{TILE_CN[other]}则有 {results[1 - j]['ukeire']} 枚。"
                            f"{TILE_CN[useful]}只对前一种切法有效，当前还有 {unseen} 枚未见。")
        rounds.append({"board": snapshot, "acceptable": [choices[winner]], "reasons": reasons})
    rng.shuffle(rounds)
    paired = list(zip(choices, clues))
    rng.shuffle(paired)
    summary = "，".join(f"切{TILE_CN[cut]}能接{TILE_CN[clue]}" for cut, clue in paired)
    return {"id": uuid.uuid4().hex, "kind": "river", "choices": [cut for cut, _ in paired],
            "rounds": rounds, "summary": f"这两个选项同为{distance}。{summary}。上家打出的那一张，让对应路线的有效牌少了一枚。"}


def build_river_pair():
    """Find an exact reversal in a bounded number of fresh and verified deals."""
    rng = random.Random()
    seeds = [rng.randrange(1, 2**31) for _ in range(8)]
    seeds.extend(rng.sample(_FALLBACK_SEEDS, len(_FALLBACK_SEEDS)))
    for seed in seeds:
        pair = _pair_from_seed(seed, rng)
        if pair:
            return pair
    raise RuntimeError("当前引擎未能重放牌河对照题的备用牌局")
