"""verify 노드: report 작성본을 원문과 대조해 통과/반려 (LLM-as-a-Judge)."""
import os
from typing import Literal
from concurrent.futures import ThreadPoolExecutor

from openai import OpenAI
from pydantic import BaseModel

MODEL = "gpt-4.1-mini"

JUDGE = """너는 메이플스토리 뉴스레터 사실 검수자다. [작성본]의 카드 이름·기간·요약·의미 네 곳 모두에서 사실 주장(날짜·수치·아이템·대상·조건)을 빠짐없이 하나씩 뽑아
claim에 적고, evidence에 그 근거가 되는 원문 문장(없으면 "없음")을 적은 뒤 status를 정해라:
- supported: 원문과 맞다. 요약·생략·바꿔 말하기도 supported다. 연도가 원문에 없어도 날짜가 맞으면 supported다.
- invented: 원문 어디에도 근거가 없다
- contradicts: 원문과 값이 다르다 (날짜, 수량, 레벨 등)
대부분의 주장은 supported다. evidence가 claim과 같은 값이면 반드시 supported로 적어라.

[작성본]
카드 이름: {name}
기간: {period}
요약: {summary}
의미: {insight}

[원문]
{text}"""


class Check(BaseModel):
    claim: str
    evidence: str
    status: Literal["supported", "invented", "contradicts"]


class Verdict(BaseModel):
    checks: list[Check]

    @property
    def errors(self) -> list[Check]:
        return [c for c in self.checks if c.status != "supported"]


def _judge(r: dict) -> Verdict:
    resp = OpenAI().responses.parse(
        model=MODEL,
        input=JUDGE.format(**{k: r.get(k, "") for k in ("name", "period", "summary", "insight", "text")}),
        text_format=Verdict,
    )
    return resp.output_parsed


def _problems(r: dict) -> list[str]:
    """반려 사유 목록. 비어 있으면 통과. 작성·검수 호출이 실패해도 예외 대신 사유로 돌려준다."""
    if r.get("error"):
        return [f"작성 실패: {r['error']}"]
    try:
        v = _judge(r)
    except Exception as e:
        return [f"검수 실패: {repr(e)[:200]}"]
    # 통과 여부는 LLM 플래그가 아니라 오류 목록으로 정한다 (플래그와 사유가 엇갈리는 일이 있었다)
    return [f"{e.status}: {e.claim} (원문: {e.evidence})" for e in v.errors]


def verify(state: dict) -> dict:
    reports = state["reports"]
    # ponytail: 판정만 병렬. 반려 시 report 재작성 루프는 반려가 자주 나오면 추가
    with ThreadPoolExecutor(4) as pool:
        problems = list(pool.map(_problems, reports))
    pairs = sorted(zip(reports, problems), key=lambda p: p[0]["rank"])
    return {
        "verified": [r for r, ps in pairs if not ps],
        "rejected": [{**r, "problems": ps} for r, ps in pairs if ps],
    }


if __name__ == "__main__":
    from collect import collect, load_env
    from report_node import run_reports
    from select_node import select

    load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY가 비어 있습니다 (.env 확인)")
    import json, sys
    # 인자로 reports JSON을 주면 report 단계를 건너뛴다 (판정만 다시 볼 때)
    if len(sys.argv) > 1:
        reports = json.load(open(sys.argv[1], encoding="utf-8"))
    else:
        reports = run_reports(select(collect({}))["selected"])
        json.dump(reports, open("reports_last.json", "w", encoding="utf-8"), ensure_ascii=False)
    out = verify({"reports": reports})
    for r in out["verified"]:
        print(f"통과  [{r['category']}] {r['name']}")
    for r in out["rejected"]:
        print(f"반려  [{r['category']}] {r['name']}\n      " + "\n      ".join(r["problems"]))
