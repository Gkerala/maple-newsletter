"""select 규칙 검사 (API·LLM 호출 없음). 실행: python -X utf8 test_select.py"""
from select_node import select


def ev(i, title, end="2027-01-31"):
    return {"notice_id": i, "category": "event", "title": title,
            "date_event_start": "2026-12-18", "date_event_end": end}


EVENTS = [
    ev("a1", "하이퍼 버닝 MAX 이벤트"),
    ev("a2", "챌린저스 월드 시즌 5"),
    ev("c1", "화이트 아르크스 출석 이벤트", "2027-01-10"),
    ev("c2", "사막의 함박눈 접속 이벤트", "2027-02-10"),
    ev("d1", "MEKA 출격! 협동 이벤트", "2027-02-01"),
    ev("d2", "긴급 구조 신호 사냥 이벤트", "2027-01-20"),
    ev("e1", "시즌 보스 힐데 격파 이벤트"),
    ev("f1", "교역 주화 상점"),
    ev("g1", "닉네임 익스프레스"),
    ev("g2", "골드리치의 비밀금고"),
]
SHOP = [{"notice_id": "s1", "category": "cashshop", "title": "캐시 아이템", "date_sale_end": "2027-01-05"}]


def ids(out):
    return [n["notice_id"] for n in out["selected"]]


# 선물 공지 1건: 선물 > A+B(시즌 우선) > C 합본 > D(곧 끝나는 것) > E
gift = [{"notice_id": "g0", "category": "notice", "title": "보상 지급 안내"}]
notices = gift + EVENTS + SHOP
out = select({"notices": notices})
assert ids(out) == ["g0", "a2", "c1+c2", "d2", "e1"], ids(out)
c = out["selected"][2]
assert [p["notice_id"] for p in c["parts"]] == ["c1", "c2"]
assert (c["date_event_start"], c["date_event_end"]) == ("2026-12-18", "2027-02-10")
reason = {r["notice_id"]: r for r in out["select_log"]}
assert len(out["select_log"]) == len(notices)  # 원본마다 기록 1줄
assert not reason["f1"]["picked"] and "제외" in reason["f1"]["reason"]
assert not reason["g1"]["picked"] and "제외" in reason["g1"]["reason"]
assert "대표 1개" in reason["a1"]["reason"] and "대표 1개" in reason["d1"]["reason"]
assert "자리 초과" in reason["g2"]["reason"] and "자리 초과" in reason["s1"]["reason"]

# 선물 공지 없음: 남은 자리는 골드리치 먼저
out = select({"notices": EVENTS + SHOP})
assert ids(out) == ["a2", "c1+c2", "d2", "e1", "g2"], ids(out)

# 이벤트가 적으면 골드리치 다음 캐시샵
out = select({"notices": [EVENTS[1], EVENTS[9]] + SHOP})
assert ids(out) == ["a2", "g2", "s1"], ids(out)

# 선물 공지 6건: 5건만, 나머지는 자리 초과
gifts = [{"notice_id": f"g{i}", "category": "notice", "title": f"선물 {i}"} for i in range(6)]
out = select({"notices": gifts + EVENTS})
assert ids(out) == [f"g{i}" for i in range(5)], ids(out)
assert "자리 초과" in {r["notice_id"]: r for r in out["select_log"]}["g5"]["reason"]
print("ok")
