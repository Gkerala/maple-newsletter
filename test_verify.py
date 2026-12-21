"""verify 노드 검사: LLM 판정을 가짜로 바꿔 분류·정렬·반려 사유·입력 불변을 확인."""
import copy

import verify_node
from verify_node import Check, Verdict, verify


def fake_judge(r):
    ok = Check(claim="출석", evidence="출석", status="supported")
    bad = Check(claim="12/31까지", evidence="없음", status="invented")
    return Verdict(checks=[ok, bad] if "가짜" in r["name"] else [ok])


verify_node._judge = fake_judge
reports = [
    {"rank": 2, "category": "event", "name": "가짜 기간", "summary": "", "period": "", "text": ""},
    {"rank": 0, "category": "notice", "name": "보상 지급", "summary": "", "period": "", "text": ""},
    {"rank": 1, "category": "event", "name": "출석 이벤트", "summary": "", "period": "", "text": ""},
]
before = copy.deepcopy(reports)
out = verify({"reports": reports})

assert [r["rank"] for r in out["verified"]] == [0, 1]
assert [r["name"] for r in out["rejected"]] == ["가짜 기간"]
assert out["rejected"][0]["problems"] == ["invented: 12/31까지 (원문: 없음)"]
assert "problems" not in out["verified"][0]
assert reports == before
assert verify({"reports": []}) == {"verified": [], "rejected": []}
print("ok")
