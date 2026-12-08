"""Public, seat-relative evidence for dealing-in decisions in four-player riichi."""

from collections import Counter

from intent_analyzer import count_visible_tiles
from mortal_engine import TILE_CN, TILE_NAMES_37, mjai_to_deaka


_SEATS = ("本家", "下家", "对家", "上家")
_SUITS = {"m": "万", "p": "筒", "s": "索"}
_ORPHANS = {"1m", "9m", "1p", "9p", "1s", "9s", "E", "S", "W", "N", "P", "F", "C"}
_CALLS = {"chi", "pon", "daiminkan", "ankan", "kakan"}
_TILES = TILE_NAMES_37[:34]
CONFIRMED_SAFE_KINDS = frozenset({"genbutsu", "no_wait"})


def _timeline(events, pov):
    """Read public turns up to the snapshot. A final unanswered discard hasn't passed."""
    declared, declarations = set(), {}
    turns = [0] * 4
    passed = [{} for _ in range(4)]
    temporary = [{} for _ in range(4)]
    pending = None
    for ev in events:
        kind = ev.get("type")
        if kind == "start_kyoku":
            declared.clear()
            declarations.clear()
            turns = [0] * 4
            passed, temporary = [{} for _ in range(4)], [{} for _ in range(4)]
            pending = None
            continue
        actor = (ev["actor"] - pov) % 4 if "actor" in ev else None
        # Intermediate dora/reach-acceptance messages alone need not advance play.
        if pending and (kind in _CALLS or kind in ("tsumo", "dahai", "reach")):
            source, tile, turn = pending
            for seat in (1, 2, 3):
                if source != seat:
                    destination = passed if seat in declared else temporary
                    destination[seat][tile] = (source, turn)
            pending = None
        if kind in ("hora", "ryukyoku", "end_kyoku"):
            pending = None
        elif kind == "reach":
            declared.add(actor)
        elif kind == "tsumo" or kind in _CALLS:
            temporary[actor].clear()
        elif kind == "dahai":
            temporary[actor].clear()
            turns[actor] += 1
            tile = mjai_to_deaka(ev["pai"])
            if actor in declared and actor not in declarations:
                declarations[actor] = (turns[actor] - 1, ev["pai"])
            pending = (actor, tile, turns[actor])
    return declarations, passed, temporary


def _safe_evidence(river, riichi, passed, temporary):
    safe = {}
    for i, discard in enumerate(river):
        tile = mjai_to_deaka(discard["pai"])
        called = "（已被鸣走）" if discard.get("called") else ""
        safe.setdefault(tile, ("现物", f"这家自己的第 {i + 1} 打是{TILE_CN[tile]}{called}。舍牌振听规则保证同牌本局对这家可通。"))
    for tile, (source, turn) in (passed if riichi else temporary).items():
        if riichi:
            note = f"这家立直后，{_SEATS[source]}第 {turn} 打的{TILE_CN[tile]}已通过。立直后见逃会持续振听，本局对这家可通。"
            label = "立直后通牌"
        else:
            note = f"{_SEATS[source]}第 {turn} 打的{TILE_CN[tile]}已通过，这家此后尚未摸牌或鸣牌。只在当前这一巡可通。"
            label = "同巡通牌"
        safe.setdefault(tile, (label, note))
    return safe


def _honor(tile, unseen, kokushi_block):
    if unseen >= 2:
        shape = "对手还能持有一张作单骑，或持有一对作双碰。"
    elif unseen == 1:
        shape = "对手最多持有一张，可作单骑，双碰所需的对子已排除。"
    else:
        shape = "对手暗手里已没有同牌，普通单骑和双碰都已排除。"
    if unseen == 0 and kokushi_block:
        return {"kind": "no_wait", "label": "听形排除",
                "detail": f"四枚{TILE_CN[tile]}全见。{shape}{kokushi_block}"}
    exception = "" if kokushi_block else "国士无双也可能等缺少的这张。"
    return {"kind": "honor", "label": f"字牌见{4 - unseen}枚",
            "detail": f"{TILE_CN[tile]}可见 {4 - unseen} 枚，未见 {unseen} 枚。{shape}{exception}"}


def _other_waits(rank, suit, visible, kokushi):
    unseen = 4 - visible[f"{rank}{suit}"]
    possible = []
    if unseen >= 1:
        possible.append("单骑")
    if unseen >= 2:
        possible.append("双碰")
    if 1 < rank < 9 and all(visible[f"{n}{suit}"] < 4 for n in (rank - 1, rank + 1)):
        possible.append("嵌张")
    edge = {3: (1, 2), 7: (8, 9)}.get(rank)
    if edge and all(visible[f"{n}{suit}"] < 4 for n in edge):
        possible.append("边张")
    if rank in (1, 9) and kokushi:
        possible.append("国士无双")
    return possible


def _suited(tile, safe, visible, kokushi_block):
    rank, suit = int(tile[0]), tile[1]
    notes, blockers = [], []
    for direction in (-1, 1):
        far = rank + 3 * direction
        if not 1 <= far <= 9:
            continue
        opposite = f"{far}{suit}"
        uses = sorted([f"{rank + i * direction}{suit}" for i in (1, 2)])
        shape = f"{TILE_CN[uses[0]]}、{TILE_CN[uses[1]]}"
        barrier = max(uses, key=visible.get)
        count = visible[barrier]
        if opposite in safe:
            blockers.append("suji")
            notes.append(f"{TILE_CN[opposite]}是该家{safe[opposite][0]}，排除{shape}的两面荣和")
        elif count == 4:
            blockers.append("wall")
            notes.append(f"{TILE_CN[barrier]}四枚全见，对手凑不出{shape}的两面搭子")
        elif count == 3:
            blockers.append("thin_wall")
            notes.append(f"{TILE_CN[barrier]}已见三枚，{shape}两面仍可能用到剩下一枚")
        else:
            blockers.append("open")
            notes.append(f"{shape}的两面仍可成立")

    exact = sum(b in ("suji", "wall") for b in blockers)
    remaining = _other_waits(rank, suit, visible, not kokushi_block)
    if exact == len(blockers):
        if not remaining:
            kind, label = "no_wait", "听形排除"
        elif all(b == "suji" for b in blockers):
            kind, label = "suji", "筋"
        else:
            kind, label = "wall", "筋与壁" if "suji" in blockers else "壁"
    elif "wall" in blockers:
        kind, label = "wall", "一侧有壁"
    elif "suji" in blockers:
        kind, label = "half_suji", "片筋"
    elif "thin_wall" in blockers:
        kind, label = "thin_wall", "薄壁"
    else:
        kind, label = "unknown", "无筋"
    residual = f"其他还须考虑{'、'.join(remaining)}。" if remaining else "其余听形也已被排除。"
    if kind == "no_wait" and rank in (1, 9):
        residual += kokushi_block
    return {"kind": kind, "label": label, "detail": "。".join(notes) + "。" + residual}


def _meld_profile(board, seat, river, melds):
    evidence, river_indices, meld_indices = [], [], []
    suits, honors = set(), False
    suit_groups = Counter()
    headlines = []
    winds = board.get("seat_winds", [None] * 4)
    round_wind = board.get("round_label", "")[:1]
    for i, meld in enumerate(melds):
        tiles = [mjai_to_deaka(t) for t in meld.get("tiles", [])]
        if not tiles:
            continue
        meld_indices.append(i)
        tile = tiles[0]
        if len(tile) == 2:
            suits.add(tile[1])
            suit_groups[tile[1]] += 1
            continue
        honors = True
        name = TILE_CN[tile]
        roles = []
        if tile in ("P", "F", "C"):
            roles.append("三元牌")
        if name == winds[seat]:
            roles.append("自风")
        if name == round_wind:
            roles.append("场风")
        if roles and len(tiles) >= 3 and len(set(tiles)) == 1:
            group = "杠子" if len(tiles) == 4 else "刻子"
            evidence.append(f"{name}的{group}是{'兼'.join(roles)}，已经有 {len(roles)} 番役牌。")
            headlines.append(("杠" if len(tiles) == 4 else "碰") + name)
    if len(suits) > 1:
        names = "、".join(_SUITS[s] for s in _SUITS if s in suits)
        evidence.append(f"已亮出的面子里同时有{names}，可以排除混一色和清一色。")
        headlines.append("两种花色已亮，排除染手")
    elif suits:
        suit = next(iter(suits))
        others = [i for i, d in enumerate(river[:6])
                  if len(mjai_to_deaka(d["pai"])) == 2 and mjai_to_deaka(d["pai"])[1] != suit]
        early_suit = any(len(mjai_to_deaka(d["pai"])) == 2 and mjai_to_deaka(d["pai"])[1] == suit for d in river[:6])
        if suit_groups[suit] >= 2 or (len(others) >= 4 and not early_suit):
            support = ""
            if others:
                river_indices += others
                support = f"，前 {min(6, len(river))} 打中另有 {len(others)} 张其他花色"
            evidence.append(f"公开数牌面子集中在{_SUITS[suit]}子{support}，可留意染手方向。")
            headlines.append(f"留意{_SUITS[suit]}子染手")
        else:
            evidence.append(f"只亮出一组{_SUITS[suit]}子面子，判断染手的依据还少。")
    if honors:
        evidence.append("已亮出的字牌排除清一色。")
    if len(melds) == 4:
        evidence.append("四组面子已固定，剩下的暗牌只能单骑等雀头。")
        headlines.insert(0, "四组面子已定，只能单骑")
    if not headlines and melds:
        last = melds[-1]
        tiles = [mjai_to_deaka(t) for t in last.get("tiles", [])]
        if tiles and last.get("type") == "chi":
            run = "".join(t[0] for t in sorted(tiles)) + _SUITS[tiles[0][1]]
            headlines.append(f"吃{run}")
        elif tiles:
            action = {"pon": "碰", "ankan": "暗杠", "kakan": "加杠", "daiminkan": "明杠"}.get(last.get("type"), "亮出")
            headlines.append(action + TILE_CN[tiles[0]])
    return evidence, river_indices, meld_indices, headlines


def build_defense_reading(board, kyoku_events=(), pov_seat=0):
    """Read all three opponents using rotated public board data, never hidden hands."""
    visible = dict(zip(_TILES, count_visible_tiles(board)))
    declarations, passed, temporary = _timeline(kyoku_events, pov_seat)
    result = []
    for seat in (1, 2, 3):
        river, melds = board["discards"][seat], board["melds"][seat]
        riichi = board["riichi_declared"][seat]
        safe = _safe_evidence(river, riichi, passed[seat], temporary[seat])
        evidence, marks, meld_marks, headlines = _meld_profile(board, seat, river, melds)
        if riichi:
            summary = "已立直，听牌已确认"
            declaration = declarations.get(seat)
            if declaration:
                i, pai = declaration
                if i < len(river) and river[i]["pai"] == pai:
                    marks.append(i)
                    summary = f"第{i + 1}打{TILE_CN[pai]}立直"
                    evidence.insert(0, f"第 {i + 1} 打以{TILE_CN[pai]}宣言立直。")
            else:
                flag = next((i for i, d in enumerate(river) if d.get("riichi")), None)
                if flag is not None:
                    marks.append(flag)
                    name = TILE_CN[river[flag]["pai"]]
                    summary = f"立直 · 第{flag + 1}打{name}横置"
                    evidence.insert(0, f"牌河第 {flag + 1} 打的{TILE_CN[river[flag]['pai']]}有立直横置标记。")
            if not kyoku_events:
                evidence.append("此局面缺少跨家的出牌顺序，已依据其本人牌河标出现物。")
        else:
            closed = all(m.get("type") == "ankan" for m in melds)
            calls = f"已鸣{sum(m.get('type') != 'ankan' for m in melds)}组"
            summary = " · ".join(headlines[:2]) if headlines else ("门清未立直" if closed else calls)
            if len(headlines) == 1 and not closed and len(melds) < 4:
                summary = f"{calls} · {summary}"
            if 0 < len(melds) < 4:
                evidence.append("其余暗牌仍可调整组合，目前能确认的是已亮出的面子，听口尚待判断。")
            if not melds:
                marks.extend(range(max(0, len(river) - 3), len(river)))
                recent = "、".join(TILE_CN[d["pai"]] for d in river[-3:])
                if recent:
                    summary = f"未立直 · 最近切{TILE_CN[river[-1]['pai']]}"
                    evidence.append(f"最近打出{recent}。仅凭这些弃牌，还看不出明确的役种或听口。")
                else:
                    evidence.append("尚无弃牌和副露，这家可以自由调整手牌。")
        exhausted_orphans = [p for p in _TILES if p in _ORPHANS and visible[p] == 4]
        tiles = {}
        for tile in _TILES:
            if tile in safe:
                label, detail = safe[tile]
                tiles[tile] = {"kind": "genbutsu", "label": label, "detail": detail}
                continue
            if len(melds) == 4:
                unseen = 4 - visible[tile]
                detail = (f"{TILE_CN[tile]}尚有 {unseen} 枚未见，对手的最后一张暗牌可能以它作雀头。"
                          if unseen else f"四枚{TILE_CN[tile]}全见，对手的单骑也已排除。")
                kind = ("honor" if len(tile) == 1 else "unknown") if unseen else "no_wait"
                tiles[tile] = {"kind": kind, "label": "只看单骑" if unseen else "听形排除", "detail": detail}
                continue
            kokushi_block = ""
            if tile in _ORPHANS:
                blocked = next((p for p in exhausted_orphans if p != tile), None)
                if melds:
                    kokushi_block = "这家已有固定面子，不能做国士无双。"
                elif blocked:
                    kokushi_block = f"国士无双还需要{TILE_CN[blocked]}，这张也已四枚全见。"
            tiles[tile] = (_honor(tile, 4 - visible[tile], kokushi_block) if len(tile) == 1
                           else _suited(tile, safe, visible, kokushi_block))
        result.append({"seat": seat, "summary": summary, "evidence": evidence, "tiles": tiles,
                       "river_indices": sorted(set(marks)), "meld_indices": meld_marks})
    return result
