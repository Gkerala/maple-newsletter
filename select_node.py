"""2단계 select: 공지(선물·보상 지급) > 이벤트 > 캐시샵 순으로 이번 주 소식을 3~5건 고른다.

선별 기준(문장): "이번 주 안에 확인하지 않으면 손해를 보는 소식"을 고른다.
  1) 선물·보상 공지는 운영자 NPC에게 직접 받아야 해서 놓치기 쉽다 → 전부 넣는다.
  2) 남은 자리는 이벤트를 분야로 나눠 분야 우선순위대로 한 장씩 채운다.
     A+B 챌린저스·육성(대표 1개) > C 출석·접속(한 카드로 묶음) > D 사냥·협동·스토리(대표 1개) > E 보스.
     F 이벤트 샵, G 편의·외형, 분야가 애매한 것은 뺀다. 단 G의 골드리치 비밀금고는 자리가 남을 때 예비로 넣는다.
  3) 그래도 자리가 남으면 캐시샵을 곧 끝나는 순으로 채운다.
분야는 제목 키워드로 나눈다(규칙이라 결과가 매번 같다). 후보마다 선택 여부와 이유(라벨)를 select_log에 남긴다.
(파일 이름이 select.py면 파이썬 표준 모듈 select를 가려서 select_node.py로 했다.)
"""
MAX_PICKS = 5  # 과제 요구: 선별 3~5건

# 이벤트 분야(우선순위 순): (이름, 제목 키워드, 대표로 먼저 고를 제목 키워드, 묶기)
# 대표 = 우선 키워드가 든 것 → 없으면 곧 끝나는 것. 묶기=True면 분야 전체를 카드 1장으로 합친다.
FIELDS = [
    ("A+B 챌린저스·육성", ("챌린저스", "버닝", "워밍업"), "챌린저스 월드 시즌", False),
    ("C 출석·접속", ("출석 이벤트", "접속 이벤트"), "", True),
    ("D 사냥·협동·스토리", ("사냥 이벤트", "리마스터 이벤트", "협동 이벤트"), "", False),
    ("E 보스", ("시즌 보스",), "", False),
]
SPARE = "골드리치"  # G 편의 중 자리가 남을 때만 넣는 예비
EXCLUDED = "제외 분야(F 이벤트 샵·G 편의·외형) 또는 분야 애매"


def _log(n: dict, picked: bool, reason: str) -> dict:
    return {"notice_id": str(n["notice_id"]), "category": n["category"], "title": n.get("title", ""),
            "picked": picked, "reason": reason}


def _end(n: dict) -> str:
    return n.get("date_event_end") or n.get("date_sale_end") or "9999"


def _field(n: dict) -> int | None:
    t = n.get("title", "")
    return next((i for i, f in enumerate(FIELDS) if any(k in t for k in f[1])), None)


def _merge(members: list[dict]) -> dict:
    """분야 전체를 카드 1장으로. report는 parts마다 상세 본문을 가져와 이어 붙인다."""
    return {**members[0], "notice_id": "+".join(str(m["notice_id"]) for m in members),
            "title": " / ".join(m["title"] for m in members), "parts": members,
            "date_event_start": min(m.get("date_event_start") or "" for m in members),
            "date_event_end": max(m.get("date_event_end") or "" for m in members)}


def _event_cards(events: list[dict], log: list[dict]) -> list[tuple[dict, list]]:
    """우선순위 순 카드 후보 [(카드, [(원본, 이유)])]. 대표에서 밀린 것·제외 분야는 log에 탈락으로 남긴다."""
    groups: list[list[dict]] = [[] for _ in FIELDS]
    spare = []
    for n in events:
        i = _field(n)
        if i is not None:
            groups[i].append(n)
        elif SPARE in n.get("title", ""):
            spare.append(n)
        else:
            log.append(_log(n, False, EXCLUDED))
    cards = []
    for (name, _, prefer, merge), members in zip(FIELDS, groups):
        if not members:
            continue
        if merge:
            cards.append((_merge(members), [(m, f"{name}: 한 카드로 묶음") for m in members]))
            continue
        rep = min(members, key=lambda n: (not prefer or prefer not in n["title"], _end(n)))
        cards.append((rep, [(rep, f"{name} 대표")]))
        log += [_log(n, False, f"{name}: 대표 1개만 싣음") for n in members if n is not rep]
    return cards + [(n, [(n, "예비(G 편의): 자리가 남아서 넣음")]) for n in spare]


def select(state: dict) -> dict:
    """LangGraph 노드. notices → selected (우선순위 순) + select_log (후보마다 선택·탈락 이유)."""
    notices = state["notices"]
    gifts = [n for n in notices if n["category"] == "notice"][:MAX_PICKS]
    log = [_log(n, True, "선물·보상 공지: 규칙상 항상 포함") for n in gifts]
    log += [_log(n, False, f"자리 초과(최대 {MAX_PICKS}건)")
            for n in notices if n["category"] == "notice" and n not in gifts]
    events = [n for n in notices if n["category"] == "event"]
    shops = sorted((n for n in notices if n["category"] == "cashshop"), key=_end)

    cards = _event_cards(events, log) + [(n, [(n, "캐시샵: 이벤트 뒤 남은 자리, 곧 끝나는 순")]) for n in shops]
    picked = []
    for card, members in cards:
        ok = len(gifts) + len(picked) < MAX_PICKS
        if ok:
            picked.append(card)
        log += [_log(m, ok, why if ok else f"자리 초과(최대 {MAX_PICKS}건): {why}") for m, why in members]
    return {"selected": gifts + picked, "select_log": log}


def format_log(log: list[dict]) -> str:
    """REPORT용 마크다운 표."""
    rows = ["| 결과 | 분류 | 제목 | 이유 |", "|---|---|---|---|"]
    for r in sorted(log, key=lambda r: not r["picked"]):
        rows.append(f"| {'선별' if r['picked'] else '탈락'} | {r['category']} | {r['title']} | {r['reason']} |")
    return "\n".join(rows)


if __name__ == "__main__":
    from collect import collect, load_env

    load_env()
    out = select(collect({}))
    print(f"선별 {len(out['selected'])}건")
    for n in out["selected"]:
        print(" -", n["category"], n["title"])
    print(format_log(out["select_log"]))
