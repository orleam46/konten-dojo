"""Two South-four discard decisions on identical tiles and different point totals."""

import random
import uuid

import riichienv

from board_utils import reconstruct_kyoku_state, rotate_kyoku_state
from defense_reading import build_defense_reading
from intent_analyzer import compute_discard_ukeire, count_visible_tiles
from mortal_engine import Q_BEST_MAX, TILE_CN, mjai_to_deaka
from score_reasoning import _score_position, add_score_reasoning, evaluate_score_swap


# Short legal replays for cold starts: seed, number of steps, acting seat,
# seat swapping scores with the actor, and whether the reference model changed its pick.
# Answers are always scored afresh; the flag only guides sampling diversity.
_REFERENCES = (
    (0, 24, 0, 1, True), (2, 27, 0, 1, True), (6, 17, 2, 1, True),
    (7, 68, 1, 2, True), (12, 50, 1, 2, True),
    (3, 42, 3, 0, False), (5, 51, 0, 1, False), (10, 43, 3, 0, False),
)
_MIN_GAP = 0.30
_SEATS = ("自家", "下家", "对家", "上家")


def _reference_events(recipe):
    seed, steps, seat, partner, _ = recipe
    order = [seat, partner] + [s for s in range(4) if s not in (seat, partner)]
    scores = [0] * 4
    for s, points in zip(order, (45000, 12000, 24000, 19000)):
        scores[s] = points
    env = riichienv.RiichiEnv(game_mode="4p-red-half", seed=seed)
    obs = env.reset(oya=3, round_wind=1, scores=scores)
    for _ in range(steps):
        actions = {}
        for p, observation in obs.items():
            legal = observation.legal_actions()
            if not legal:
                continue
            reaction = next((a for a in legal if a.action_type in
                             (riichienv.ActionType.RIICHI, riichienv.ActionType.PASS)), None)
            if reaction is not None:
                actions[p] = reaction
                continue
            discards = [a for a in legal if a.action_type == riichienv.ActionType.DISCARD]
            if discards:
                hand = env.hands[p]

                def order_cut(action):
                    tile = action.tile
                    distance = riichienv.calculate_shanten([t for t in hand if t != tile])
                    return distance, tile // 4 < 27, -abs(4 - (tile // 4 % 9)), tile

                actions[p] = min(discards, key=order_cut)
            else:
                actions[p] = legal[0]
        obs = env.step(actions)
    if seat not in obs:
        return None
    return env.mjai_log, seat


def _choices(rankings):
    """Each board must have a clear full-policy first choice among legal plain discards."""
    for ranked in rankings:
        if len(ranked) < 2 or ranked[0]["mjai"]["type"] != "dahai":
            return None
        if ranked[0]["q"] - ranked[1]["q"] < _MIN_GAP:
            return None
    best = [ranked[0]["mjai"]["pai"] for ranked in rankings]
    if best[0] != best[1]:
        return best if mjai_to_deaka(best[0]) != mjai_to_deaka(best[1]) else None
    # For a stable choice, use the most competitive different discard in either world.
    rivals = [(ranked[0]["q"] - c["q"], c["mjai"]["pai"]) for ranked in rankings for c in ranked[1:]
              if c["mjai"]["type"] == "dahai" and mjai_to_deaka(c["mjai"]["pai"]) != mjai_to_deaka(best[0])]
    if not rivals:
        return None
    return [best[0], min(rivals)[1]]


def _make_pair(events, seat, model):
    snapshot = reconstruct_kyoku_state(events)
    if snapshot["bakaze"] != "S" or snapshot["kyoku"] != 4:
        return None
    # Rebuild the public projection, never returning event streams or opponent hands.
    board = rotate_kyoku_state(snapshot, seat)
    board["game_mode"] = "4p-red-half"
    pair = evaluate_score_swap(board, events, seat, model)
    if pair is None:
        return None
    own_ranks = [sum(x > scores[0] for x in scores[1:]) for scores in (board["scores"], pair.changed_scores)]
    if own_ranks[0] == own_ranks[1]:
        return None
    rankings = (pair.original, pair.hypothetical)
    choices = _choices(rankings)
    if choices is None:
        return None
    random.shuffle(choices)
    visible = count_visible_tiles(board)
    reading = build_defense_reading(board, events, seat)
    declared = [r for r in reading if board["riichi_declared"][r["seat"]]]
    metrics = {}
    facts = {}
    for p in choices:
        info = metrics[p] = compute_discard_ukeire(board, p, visible=visible)
        distance = "听牌" if info["shanten"] == 0 else f"{info['shanten']} 向听"
        facts[p] = f"切{TILE_CN[p]}后是{distance}，有效牌有 {info['ukeire_kinds']} 种、尚有 {info['ukeire']} 枚未见。"
        for r in declared:
            evidence = r["tiles"][mjai_to_deaka(p)]
            facts[p] += f"对立直的{_SEATS[r['seat']]}，{evidence['detail']}"

    rounds = []
    for scores, ranked in zip((board["scores"], pair.changed_scores), rankings):
        by_tile = {c["mjai"]["pai"]: c["q"] for c in ranked if c["mjai"]["type"] == "dahai"}
        best = max(by_tile[p] for p in choices)
        accepted = [p for p in choices if best - by_tile[p] <= Q_BEST_MAX]
        variant = dict(board, scores=list(scores))
        options = [{"pai": p, "mjai_type": "dahai", **metrics[p]} for p in sorted(choices, key=by_tile.get, reverse=True)]
        add_score_reasoning(variant, options, reading)
        reasons = {}
        for opt in options:
            p = opt["pai"]
            note = opt.get("score_note") or f"{_score_position(scores)}。"
            reasons[p] = note + facts[p]
        rounds.append({"board": variant, "acceptable": accepted, "reasons": reasons})

    # Neither the option order nor the order of high/low score reveals the intended answer.
    random.shuffle(rounds)
    points = [r["board"]["scores"][0] for r in rounds]
    picks = [r["acceptable"][0] for r in rounds]
    conclusion = (f"两轮都首选切{TILE_CN[picks[0]]}。" if picks[0] == picks[1] else
                  f"首选从切{TILE_CN[picks[0]]}变为切{TILE_CN[picks[1]]}。")
    summary = (f"手牌、摸切和立直记录相同。只交换自家和{_SEATS[pair.partner]}的局初点数，"
               f"本巡自家从 {points[0]} 点变为 {points[1]} 点，Mortal {conclusion}")
    return {"id": uuid.uuid4().hex, "kind": "score", "choices": choices,
            "rounds": rounds, "summary": summary}


def build_score_pair(bank):
    """Read a few existing South-four positions, then try bounded, verified replays."""
    want_flip = random.random() < 0.75
    with bank.lock:
        pool = list(bank.pool.get("all_last", ()))
        recent = list(getattr(bank, "_recent_score_pairs", ()))
    warm = []
    for snap in pool:
        replay = snap.get("replay", {})
        key = ("pool", replay.get("seed"), len(replay.get("steps", ())), snap["pov_seat"])
        if key not in recent:
            warm.append((key, snap))
    random.shuffle(warm)
    refs = list(_REFERENCES)
    random.shuffle(refs)

    def priority(spec):
        key = ("reference", spec[0])
        last_used = recent.index(key) if key in recent else -1
        return spec[4] != want_flip, last_used

    refs.sort(key=priority)
    sources = [(key, snap, None) for key, snap in warm[:2]]
    sources.extend((("reference", spec[0]), None, spec) for spec in refs[:3])
    selected = None
    for key, snap, recipe in sources:
        source = (snap["kyoku_events"], snap["pov_seat"]) if snap is not None else _reference_events(recipe)
        if source is None:
            continue
        candidate = _make_pair(*source, bank.model)
        if candidate is None:
            continue
        if selected is None:
            selected = key, candidate
        a, b = [r["acceptable"] for r in candidate["rounds"]]
        if (a != b) == want_flip:
            selected = key, candidate
            break
    if selected is None:
        raise ValueError("当前模型没有在备选南四局中找到评分清晰的两手。")
    key, candidate = selected
    with bank.lock:
        recent = list(getattr(bank, "_recent_score_pairs", ()))
        bank._recent_score_pairs = (recent + [key])[-3:]
    return candidate
