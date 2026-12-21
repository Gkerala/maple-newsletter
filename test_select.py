"""select 노드 검사: LLM 호출은 가짜로 바꾼다. 실행: python test_select.py"""
import select_node
from select_node import Decision

notices = (
    [{"notice_id": f"g{i}", "category": "notice", "title": "선물"} for i in range(2)]
    + [{"notice_id": f"c{i}", "category": "cashshop", "title": "캐시"} for i in range(2)]
    + [{"notice_id": f"e{i}", "category": "event", "title": "이벤트"} for i in range(4)]
)

# 1) 선물 공지는 항상 맨 앞, LLM 몫은 남은 3자리. 없는 id·중복은 버리고, 이벤트가 캐시샵보다 앞,
#    k를 넘게 고르면 자리 초과로 탈락, 응답에 빠진 후보도 탈락으로 기록
asked = {}
def fake_llm(candidates, k):
    asked["k"], asked["n"] = k, len(candidates)
    D = Decision
    return [D(notice_id="c0", pick=True, reason="r"), D(notice_id="e3", pick=True, reason="r"),
            D(notice_id="없는id", pick=True, reason="r"), D(notice_id="e3", pick=True, reason="dup"),
            D(notice_id="e1", pick=True, reason="r"), D(notice_id="e0", pick=True, reason="r"),
            D(notice_id="c1", pick=False, reason="캐시샵 후순위")]
select_node._ask_llm = fake_llm
out = select_node.select({"notices": notices})
got = [n["notice_id"] for n in out["selected"]]
log = {r["notice_id"]: r for r in out["select_log"]}
assert asked == {"k": 3, "n": 6}, asked
assert got == ["g0", "g1", "e3", "e1", "c0"], got
assert len(out["select_log"]) == len(notices), out["select_log"]
assert not log["e0"]["picked"] and "자리 초과" in log["e0"]["reason"], log["e0"]
assert log["c1"]["reason"] == "캐시샵 후순위", log["c1"]
assert not log["e2"]["picked"] and log["e2"]["reason"] == "LLM 응답에 빠짐", log["e2"]
assert sum(r["picked"] for r in out["select_log"]) == len(got)

# 2) 선물 공지가 5건 이상이면 LLM을 부르지 않고, 넘친 것과 나머지는 자리 초과로 기록
def boom(*_):
    raise AssertionError("LLM 호출하면 안 됨")
select_node._ask_llm = boom
many = [{"notice_id": f"g{i}", "category": "notice"} for i in range(6)] + notices[2:]
out = select_node.select({"notices": many})
assert len(out["selected"]) == 5
assert len(out["select_log"]) == len(many) and sum(r["picked"] for r in out["select_log"]) == 5

print("ok")
