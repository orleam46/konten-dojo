"""Teach one-draw discard efficiency from the tiles visible to the acting player."""

from collections import Counter

import riichienv

from board_utils import _hand_to_136
from intent_analyzer import compute_discard_ukeire, count_visible_tiles
from mortal_engine import TILE_CN, TILE_NAMES_37, mjai_to_deaka


_DISCARD_TYPES = ("dahai", "reach")
_ORPHANS = {"1m", "9m", "1p", "9p", "1s", "9s", "E", "S", "W", "N", "P", "F", "C"}


def _distance(shanten):
    return "听牌" if shanten == 0 else f"{shanten} 向听"


def _format_draws(tiles):
    ordered = sorted(tiles.items(), key=lambda t: -t[1])
    names = "、".join(f"{TILE_CN[p]}（{n}枚）" for p, n in ordered[:3])
    return f"{names}等 {len(tiles)} 种" if len(tiles) > 3 else names


def _compare(pai, info, other, ref):
    here, there = f"切{TILE_CN[pai]}", f"切{TILE_CN[other]}"
    if info["shanten"] != ref["shanten"]:
        return f"{here}后是{_distance(info['shanten'])}，{there}后是{_distance(ref['shanten'])}。"

    draws = {t["pai"]: t["rem"] for t in info["tiles"]}
    ref_draws = {t["pai"]: t["rem"] for t in ref["tiles"]}
    gained = {p: n for p, n in draws.items() if p not in ref_draws}
    lost = {p: n for p, n in ref_draws.items() if p not in draws}
    state = "都能听牌" if info["shanten"] == 0 else f"都是{_distance(info['shanten'])}"
    if not gained and not lost:
        return f"与{there}相比，两手{state}，下一摸的有效牌种和未见枚数也相同。"
    effects = []
    if gained:
        effects.append(f"只有{here}能接{_format_draws(gained)}")
    if lost:
        effects.append(f"只有{there}能接{_format_draws(lost)}")
    return f"两手{state}。{'，'.join(effects)}。"


def _all_sets(tiles):
    """Whether the tiles can be fully partitioned into triplets/sequences."""
    if not tiles:
        return True
    first = min(tiles)
    blocks = [[first] * 3]
    if len(first) == 2 and int(first[0]) <= 7:
        blocks.append([f"{int(first[0]) + i}{first[1]}" for i in range(3)])
    for block in blocks:
        rest = tiles.copy()
        for tile in block:
            if tile not in rest:
                break
            rest.remove(tile)
        else:
            if _all_sets(rest):
                return True
    return False


def _single_wait_shape(hand, effective):
    # A draw can act as the pair exactly when removing its matching singleton
    # leaves nothing but made sets. Two such ends can witness a nobetan shape.
    single_waits = []
    for p in effective:
        if p in hand:
            rest = hand.copy()
            rest.remove(p)
            if _all_sets(rest):
                single_waits.append(p)
    for lo in single_waits:
        if len(lo) != 2 or int(lo[0]) > 6:
            continue
        run = [f"{int(lo[0]) + i}{lo[1]}" for i in range(4)]
        hi = run[-1]
        if hi in single_waits and all(t in hand for t in run):
            rest = hand.copy()
            for t in run:
                rest.remove(t)
            if _all_sets(rest):
                return (f"{TILE_CN[lo]}到{TILE_CN[hi]}四张相连，形成延单骑。两端任摸一张都能作雀头，"
                        "另外三张刚好组成顺子。")
    if len(effective) == 1 and single_waits:
        return f"手里留着{TILE_CN[single_waits[0]]}作单骑，再摸一张就凑成雀头，其余的牌已经能组成面子。"
    return None


def _two_sided_growth(counts, focus, visible):
    """Live ways for an isolated suited tile to pick up a two-sided neighbor."""
    if not focus or len(focus) != 2 or counts[focus] != 1:
        return []
    rank, suit = int(focus[0]), focus[1]
    adjacent = [n for n in range(max(1, rank - 2), min(9, rank + 2) + 1) if n != rank]
    if any(counts[f"{n}{suit}"] for n in adjacent):
        return []
    growth = []
    for neighbor in (rank - 1, rank + 1):
        lo, hi = sorted((neighbor, rank))
        if 1 < lo and hi < 9:
            needed = [f"{n}{suit}" for n in (neighbor, lo - 1, hi + 1)]
            if all(visible[TILE_NAMES_37.index(t)] < 4 for t in needed):
                growth.append(TILE_CN[f"{neighbor}{suit}"])
    return growth


def _route_or_shape(hand, pai, focus, info, same_draws, visible):
    """Give a route that attains the reported minimum, or a witnessed sequence."""
    counts = Counter(hand)
    shanten = info["shanten"]
    if len(hand) == 13:
        orphans = {p for p in counts if p in _ORPHANS}
        orphans_pair = any(counts[p] >= 2 for p in orphans)
        if 13 - len(orphans) - int(orphans_pair) == shanten:
            pair_text = "已有一对幺九牌" if orphans_pair else "还缺一对作雀头"
            return f"手里有 {len(orphans)} 种幺九牌，{pair_text}。按国士无双计算是{_distance(shanten)}。"
        pairs = sum(n >= 2 for n in counts.values())
        if 6 - pairs + max(0, 7 - len(counts)) == shanten:
            return f"手里有 {pairs} 种对子，按七对子计算是{_distance(shanten)}。"

    # If the other cut breaks a sequence fragment here, prove that completing
    # it can actually reduce shanten with the fragment committed as a meld.
    # This avoids explaining, for example, two tiles borrowed from a made set.
    effective = [t["pai"] for t in info["tiles"]]
    if shanten == 0:
        single_wait = _single_wait_shape(hand, effective)
        if single_wait:
            return single_wait
    if focus and len(focus) == 2 and counts[focus]:
        rank, suit = int(focus[0]), focus[1]
        candidates = []
        for other_rank in range(max(1, rank - 2), min(9, rank + 2) + 1):
            other = f"{other_rank}{suit}"
            if other == focus or not counts[other]:
                continue
            lo, hi = sorted((rank, other_rank))
            if hi - lo == 2:
                ends = [lo + 1]
                label = "嵌张"
            else:
                ends = [n for n in (lo - 1, hi + 1) if 1 <= n <= 9]
                label = "两面" if len(ends) == 2 else "边张"
            good = [f"{n}{suit}" for n in ends if f"{n}{suit}" in effective]
            if len(good) != len(ends):
                continue
            remainder = hand.copy()
            remainder.remove(focus)
            remainder.remove(other)
            if int(riichienv.calculate_shanten(_hand_to_136(remainder))) > shanten - 1:
                continue
            shape = f"{TILE_CN[f'{lo}{suit}']}、{TILE_CN[f'{hi}{suit}']}"
            names = "或".join(TILE_CN[t] for t in good)
            tail = "就能组成和牌形" if shanten == 0 else "既能补成顺子，也能降低向听数"
            candidates.append((len(good), f"留下{shape}的{label}搭子，摸到{names}{tail}。"))
        if candidates:
            return max(candidates, key=lambda pair: pair[0])[1]

    cut = mjai_to_deaka(pai)
    if counts[cut] == 0:
        if len(cut) == 1:
            growth = _two_sided_growth(counts, focus, visible) if same_draws and shanten > 0 else []
            if growth:
                return (f"{TILE_CN[cut]}要靠同牌凑对子。留下孤张{TILE_CN[focus]}，"
                        f"还可以摸{'或'.join(growth)}搭成两面。")
            return f"{TILE_CN[cut]}是单张字牌，要先摸到同一张才能组成对子。"
        rank, suit = int(cut[0]), cut[1]
        if not any(counts[f"{n}{suit}"] for n in range(max(1, rank - 2), min(9, rank + 2) + 1)):
            return f"{TILE_CN[cut]}是孤张，原手里没有另一张同牌，也没有能与它搭成顺子的牌。"
    return None


def _river_furiten(hand, pai, river):
    # A dead structural wait can still cause discard furiten. Test every
    # self-discard, including called-away tiles and this hypothetical discard.
    discarded = {mjai_to_deaka(d["pai"]) for d in river}
    discarded.add(mjai_to_deaka(pai))
    waits = [
        TILE_CN[p] for p in TILE_NAMES_37[:34] if p in discarded
        and hand.count(p) < 4 and riichienv.calculate_shanten(_hand_to_136(hand + [p])) == -1
    ]
    if waits:
        return f"自己的弃牌里有{'、'.join(waits)}，属于这手牌的和牌张。按舍牌振听规则，这组听牌只能自摸。"
    return None


def explain_options(board, options):
    """Attach immediate metrics and Chinese teaching notes to ranked discard options.

    `board` is rotated to seat 0. No opponent hands, model probabilities or
    rollout results are inputs to the rules. Other action types are untouched.
    """
    original = board.get("human_hand", [])
    if len(original) not in (2, 5, 8, 11, 14):
        return
    cuts = list(dict.fromkeys(
        o.get("pai") for o in options
        if o.get("mjai_type") in _DISCARD_TYPES and o.get("pai") in original
    ))
    if not cuts:
        return
    visible = count_visible_tiles(board)
    metrics = {p: compute_discard_ukeire(board, p, include_tiles=True, visible=visible) for p in cuts}
    river = board.get("discards", [[], [], [], []])[0]
    for opt in options:
        pai = opt.get("pai")
        if opt.get("mjai_type") not in _DISCARD_TYPES or pai not in metrics:
            continue
        info = metrics[pai]
        opt.update(info)
        hand = list(original)
        hand.remove(pai)
        hand = [mjai_to_deaka(p) for p in hand]
        # Compare to the highest-ranked distinct cut in THIS set of options.
        other = next((p for p in cuts if p != pai), None)
        notes = []
        focus = mjai_to_deaka(other) if other and mjai_to_deaka(other) != mjai_to_deaka(pai) else None
        same_draws = bool(other and info["shanten"] == metrics[other]["shanten"]
                          and info["tiles"] == metrics[other]["tiles"])
        shape = _route_or_shape(hand, pai, focus, info, same_draws, visible)
        if shape:
            notes.append(shape)
        if other:
            line = _compare(pai, info, other, metrics[other])
            opt["comparison"] = {"pai": other, "text": line}
            notes.append(line)
        elif not shape:
            draws = {t["pai"]: t["rem"] for t in info["tiles"]}
            detail = f"下一摸的有效牌有{_format_draws(draws)}" if draws else "有效牌已全部可见"
            notes.append(f"打出后是{_distance(info['shanten'])}，{detail}。")
        if info["shanten"] == 0:
            furiten = _river_furiten(hand, pai, river)
            if furiten:
                notes.append(furiten)
        opt["reasoning"] = notes
