"""collect → select → report(공지마다 병렬) → verify → publish 를 LangGraph로 잇는다.

실행: python graph.py          (dry-run, 메시지 JSON만 출력)
      python graph.py --send   (Discord 웹훅으로 실제 발송)
"""
import json
import operator
import os
import sys
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send


class State(TypedDict, total=False):
    notices: list
    selected: list
    select_log: list  # 후보마다 선별·탈락 이유
    reports: Annotated[list, operator.add]  # report 병렬 결과를 이어 붙인다
    verified: list
    rejected: list
    published: int


def fan_out(state: State):
    """선별 공지마다 report 하나씩 병렬 실행. 선별 0건이면 verify로 바로."""
    if not state["selected"]:
        return "verify"
    return [Send("report", {"notice": n, "rank": i}) for i, n in enumerate(state["selected"])]


def build(collect, select, report, verify, publish):
    g = StateGraph(State)
    for name, fn in [("collect", collect), ("select", select), ("report", report),
                     ("verify", verify), ("publish", publish)]:
        g.add_node(name, fn)
    g.add_edge(START, "collect")
    g.add_edge("collect", "select")
    g.add_conditional_edges("select", fan_out, ["report", "verify"])
    g.add_edge("report", "verify")
    g.add_edge("verify", "publish")
    g.add_edge("publish", END)
    return g.compile()


def main():
    from collect import collect, load_env
    from publish_node import publish
    from report_node import report_one
    from select_node import select
    from verify_node import verify

    load_env()
    if "--send" in sys.argv:
        os.environ["PUBLISH"] = "1"
    # ponytail: 넥슨 API 초당 5건 제한, report 병렬 수를 4로 묶는다
    out = build(collect, select, report_one, verify, publish).invoke(
        {"reports": []}, {"max_concurrency": 4})
    print(f"수집 {len(out['notices'])} · 선별 {len(out['selected'])} · 통과 {len(out['verified'])}"
          f" · 반려 {len(out['rejected'])} · 발송 {out['published']}", file=sys.stderr)
    # 기준대로 골랐는지·반려를 어떻게 처리했는지 확인용 기록 (REPORT.md 근거)
    with open("run_log_last.json", "w", encoding="utf-8") as f:
        json.dump({k: out.get(k) for k in ("select_log", "verified", "rejected", "published")},
                  f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
