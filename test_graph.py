"""가짜 노드로 그래프 연결만 확인한다 (API·LLM 호출 없음)."""
import time

from graph import build


def fake_report(s):
    time.sleep(0.05 * (3 - s["rank"]))  # 늦게 시작한 것이 먼저 끝나도
    return {"reports": [{"id": s["notice"]["id"], "rank": s["rank"]}]}


def fake_verify(s):
    rs = sorted(s["reports"], key=lambda r: r["rank"])
    return {"verified": [r for r in rs if r["id"] != "bad"], "rejected": [r for r in rs if r["id"] == "bad"]}


def run(notices):
    g = build(lambda s: {"notices": notices},
              lambda s: {"selected": s["notices"]},
              fake_report, fake_verify,
              lambda s: {"published": len(s["verified"])})
    return g.invoke({"reports": []})


out = run([{"id": "a"}, {"id": "bad"}, {"id": "c"}])
assert [r["id"] for r in out["verified"]] == ["a", "c"], out
assert [r["id"] for r in out["rejected"]] == ["bad"]
assert len(out["reports"]) == 3 and out["published"] == 2

empty = run([])  # 선별 0건이어도 publish까지 간다
assert empty["reports"] == [] and empty["published"] == 0
print("ok")
