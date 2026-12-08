"""Explain a hand-speed tradeoff and compare Mortal under two score situations."""

import json
import logging
from dataclasses import dataclass

from board_utils import reconstruct_kyoku_state
from defense_reading import CONFIRMED_SAFE_KINDS
from intent_analyzer import _serialize_events_by_seat
from mortal_engine import TILE_CN, V4PlayerState, mjai_to_deaka


_SEATS = ("自家", "下家", "对家", "上家")
_LOG = logging.getLogger(__name__)


def _final_round(board):
    mode = board.get("game_mode")
    final = {"4p-red-east": "东4局", "4p-red-half": "南4局"}.get(mode)
    return bool(final and final == board.get("round_label"))


def _pressure_seats(board):
    riichi = board.get("riichi_declared", [False] * 4)
    melds = board.get("melds", [[], [], [], []])
    return [
        s for s in (1, 2, 3) if riichi[s]
        or sum(m.get("type") in ("chi", "pon", "kakan", "daiminkan") for m in melds[s]) >= 2
    ]


def _score_position(scores):
    own = scores[0]
    higher = sorted(x for x in scores[1:] if x > own)
    lower = sorted((x for x in scores[1:] if x < own), reverse=True)
    tied = [s for s in (1, 2, 3) if scores[s] == own]
    if tied:
        return f"自家与{'、'.join(_SEATS[s] for s in tied)}同为 {own} 点"
    rank = ("一", "二", "三", "四")[len(higher)]
    gaps = []
    if higher:
        gaps.append(f"距上一位 {higher[0] - own} 点")
    if lower:
        gaps.append(f"领先下一位 {own - lower[0]} 点")
    return f"自家暂列{rank}位，{'，'.join(gaps)}"


def _distance(n):
    return "听牌" if n == 0 else f"{n} 向听"


def _attach(opt, line):
    opt["score_note"] = line
    opt.setdefault("reasoning", []).append(line)


def add_score_reasoning(board, options, defense_reading):
    """Attach the score context to the choices that actually demonstrate a tradeoff."""
    scores = board.get("scores")
    if not scores or len(scores) != 4 or not options:
        return
    threats = _pressure_seats(board)
    final = _final_round(board)
    if not threats and not final:
        return
    position = _score_position(scores)
    cuts = [
        o for o in options if o.get("mjai_type") == "dahai" and o.get("pai") in TILE_CN
        and isinstance(o.get("shanten"), int) and isinstance(o.get("ukeire"), int)
    ]
    evidence = {r["seat"]: r.get("tiles", {}) for r in defense_reading or []}
    if threats and cuts and all(s in evidence for s in threats):
        safe, others = [], []
        for o in cuts:
            p = mjai_to_deaka(o["pai"])
            covered = all(evidence[s].get(p, {}).get("kind") in CONFIRMED_SAFE_KINDS for s in threats)
            (safe if covered else others).append(o)
        if safe and others:
            # Explain the first-ranked cut against a comparable alternative.
            def speed(opt):
                return opt["shanten"], -opt["ukeire"]

            first = cuts[0]
            guard = first if first in safe else min(safe, key=speed)
            push = first if first in others else min(others, key=speed)
            g, p = guard["shanten"], push["shanten"]
            gp, pp = TILE_CN[guard["pai"]], TILE_CN[push["pai"]]
            seats = "、".join(_SEATS[s] for s in threats)
            if g > p:
                _attach(guard, f"{position}。{gp}这一巡对{seats}可通，会从切{pp}可保留的{_distance(p)}退到{_distance(g)}。")
                _attach(push, f"切{pp}保留{_distance(p)}，比切{gp}少 {g-p} 向听。这里若要继续进攻，就要切出尚未对{seats}全部确认安全的牌。")
                return
            if g == p:
                cost = push["ukeire"] - guard["ukeire"]
                if cost > 0:
                    tradeoff = f"有效进张少 {cost} 枚，是可以保留向听的兜牌选择"
                elif cost < 0:
                    tradeoff = f"有效进张还多 {-cost} 枚"
                else:
                    tradeoff = "下一摸的有效枚数也相同"
                _attach(guard, f"{position}。{gp}这一巡对{seats}可通。和切{pp}同为{_distance(g)}，{tradeoff}。")
                if first is push:
                    _attach(push, f"切{pp}保留{_distance(p)}、有 {push['ukeire']} 枚有效进张。"
                                  f"保留这个向听数，也可以切本巡对{seats}可通的{gp}。")
                return
            _attach(guard, f"{position}。{gp}这一巡对{seats}可通，切后还能保留{_distance(g)}。切{pp}则要退到{_distance(p)}。")
            if first is push:
                _attach(push, f"切{pp}要退到{_distance(p)}。本巡另有对{seats}可通的{gp}，切后为{_distance(g)}。")
            return
    # Near a placement boundary the deposit can matter before the hand is settled.
    if final:
        plain = {o.get("pai") for o in cuts}
        reach = next((o for o in options if o.get("mjai_type") == "reach" and o.get("pai") in plain), None)
        if reach:
            crossed = [s for s in (1, 2, 3) if scores[0] - 1000 <= scores[s] <= scores[0]]
            if crossed:
                s = crossed[0]
                relative = scores[0] - 1000 - scores[s]
                gap = f"与{_SEATS[s]}同点" if relative == 0 else f"比{_SEATS[s]}少 {-relative} 点"
                _attach(reach, f"{position}。立直成立后暂时{gap}，默听则保留当前点数。")
                return
        if len(set(scores)) > 1 and (len(cuts) >= 2 or reach):
            _attach(options[0], f"{board['round_label']}，{position}。")


def _swapped_position(board, events, seat):
    """Swap opening scores, retaining all riichi payments in their original seats."""
    starts = [i for i, e in enumerate(events) if e.get("type") == "start_kyoku"]
    if len(starts) != 1:
        return None
    start = starts[0]
    original = events[start].get("scores", [])
    if len(original) != 4 or any(x < 0 for x in original):
        return None
    if any(e["type"] in ("hora", "ryukyoku", "end_kyoku") or "scores" in e for e in events[start + 1:]):
        return None
    snapshot = reconstruct_kyoku_state(events[start:])
    current = [snapshot["scores"][(seat + i) % 4] for i in range(4)]
    if current != board.get("scores") or sorted(snapshot["hands"][seat]) != sorted(board["human_hand"]):
        return None
    other = max(range(1, 4), key=lambda i: abs(original[seat] - original[(seat + i) % 4]))
    partner = (seat + other) % 4
    if original[seat] == original[partner]:
        return None
    changed = original.copy()
    changed[seat], changed[partner] = original[partner], original[seat]
    # A historical declaration must still have been legal at the changed scores.
    if any(e["type"] in ("reach", "reach_accepted") and changed[e["actor"]] < 1000 for e in events[start:]):
        return None
    current_changed = current[0] + changed[seat] - original[seat]
    return start, other, changed, current_changed


@dataclass
class ScoreSwap:
    partner: int
    changed_scores: list
    original: list
    hypothetical: list


def evaluate_score_swap(board, kyoku_events, pov_seat, model):
    """Evaluate identical public event streams with different opening scores in one batch."""
    if model is None or not kyoku_events:
        return None
    try:
        swap = _swapped_position(board, kyoku_events, pov_seat)
        if swap is None:
            return None
        start, partner, changed, new_points = swap
        # Keep other hands and draws masked. Only the score field changes between inputs.
        public = _serialize_events_by_seat(kyoku_events)[pov_seat]
        altered = public.copy()
        altered[start] = json.dumps(dict(json.loads(public[start]), scores=changed), separators=(",", ":"))
        states = []
        for stream in (public, altered):
            state = V4PlayerState(pov_seat, quick_eval=True)
            state.queue_events(stream)
            states.append((state, pov_seat, "konten"))
        results = model.evaluate_batch(states)
    except (KeyError, IndexError, TypeError, ValueError, RuntimeError) as exc:
        _LOG.warning("无法重建本巡的点数对照，已跳过：%s", exc)
        return None
    if len(results) != 2:
        return None
    original, hypothetical = [r.get("candidates", []) for r in results]
    if not original or not hypothetical:
        return None

    def legal_signature(candidates):
        return {(c["idx"], c["mjai"]["type"], c["mjai"].get("pai"),
                 tuple(sorted(c["mjai"].get("consumed", ())))) for c in candidates}

    if legal_signature(original) != legal_signature(hypothetical):
        return None
    scores = list(board["scores"])
    scores[partner] -= new_points - scores[0]
    scores[0] = new_points
    return ScoreSwap(partner, scores, original, hypothetical)


def score_comparison(board, options, kyoku_events, pov_seat, model):
    """Only report plain discards that the user can compare in the current options."""
    if not (_pressure_seats(board) or _final_round(board)):
        return None
    shown = {o.get("pai") for o in options if o.get("mjai_type") == "dahai"}
    if len(shown) < 2 or options[0].get("mjai_type") != "dahai":
        return None
    pair = evaluate_score_swap(board, kyoku_events, pov_seat, model)
    if pair is None:
        return None
    first, second = pair.original[0]["mjai"], pair.hypothetical[0]["mjai"]
    if first["type"] != "dahai" or second["type"] != "dahai":
        return None
    a, b = first["pai"], second["pai"]
    if a != options[0].get("pai") or b not in shown:
        return None
    points = board["scores"][0]
    prefix = (f"只交换自家与{_SEATS[pair.partner]}的局初点数，沿用相同的摸切与立直记录。"
              f"此巡自家从 {points} 点变为 {pair.changed_scores[0]} 点，")
    if a == b:
        return prefix + f"Mortal 两次都首选切{TILE_CN[a]}。"
    return prefix + f"Mortal 首选从切{TILE_CN[a]}改为切{TILE_CN[b]}。"
