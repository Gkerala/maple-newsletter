"""2단계 select: 공지(선물·보상 지급) > 이벤트 > 캐시샵 순으로 이번 주 소식을 3~5건 고른다.

선별 기준(문장): "이번 주 안에 확인하지 않으면 손해를 보는 소식"을 고른다.
  1) 선물·보상 공지는 운영자 NPC에게 직접 받아야 해서 놓치기 쉽다 → LLM 판단 없이 전부 넣는다.
  2) 남은 자리는 LLM이 이벤트·캐시샵 공지를 서로 비교해서 채운다.
     이벤트 > 캐시샵, 곧 끝나는 것·보상이 큰 것·모든 유저가 참여 가능한 것 우선, 비슷한 공지는 대표 하나만.
점수 대신 후보마다 선택 여부와 이유(라벨)를 받아 select_log에 남긴다.
(파일 이름이 select.py면 파이썬 표준 모듈 select를 가려서 select_node.py로 했다.)
"""
import json
import os

from pydantic import BaseModel

MAX_PICKS = 5  # 과제 요구: 선별 3~5건
MODEL = "gpt-4.1-mini"
PRIORITY = {"notice": 0, "event": 1, "cashshop": 2}

PROMPT = """너는 메이플스토리 주간 뉴스레터 편집자다.
아래 공지 중 이번 주 독자(가볍게 플레이하는 일반 유저)에게 꼭 알릴 것을 최대 {k}개 고른다.
모든 공지에 대해 notice_id, pick(고르면 true), reason(한 문장)을 돌려줘.
reason은 고른 이유 또는 탈락 이유다. 탈락 이유는 "중복(같은 이벤트의 다른 공지)", "캐시샵이라 이벤트보다 후순위",
"일부 유저만 참여", "기간이 길어 다음 주에도 알릴 수 있음"처럼 구체적으로 쓴다.
규칙:
- 공지끼리 비교해서 고른다. 비슷한 공지(같은 이벤트의 여러 공지, 같은 상품 묶음)는 대표 하나만.
- 이벤트(event)를 캐시샵(cashshop)보다 먼저 고려한다.
- 참여 기간이 곧 끝나거나 보상이 큰 것, 모든 유저가 참여할 수 있는 것을 앞에 둔다.
- 고른 것을 중요한 순서대로 먼저 나열한다.

공지 목록(JSON):
{items}"""


class Decision(BaseModel):
    notice_id: str
    pick: bool
    reason: str


class Decisions(BaseModel):
    decisions: list[Decision]


def _brief(n: dict) -> dict:
    """LLM에 보낼 요약: 본문·URL은 빼고 제목과 기간만."""
    return {k: v for k, v in n.items() if k not in ("url", "text")}


def _ask_llm(candidates: list[dict], k: int) -> list[Decision]:
    from openai import OpenAI

    items = json.dumps([_brief(n) for n in candidates], ensure_ascii=False)
    resp = OpenAI().responses.parse(
        model=MODEL,
        input=PROMPT.format(k=k, items=items),
        text_format=Decisions,
    )
    return resp.output_parsed.decisions


def _log(n: dict, picked: bool, reason: str) -> dict:
    return {"notice_id": str(n["notice_id"]), "category": n["category"], "title": n.get("title", ""),
            "picked": picked, "reason": reason}


def select(state: dict) -> dict:
    """LangGraph 노드. notices → selected (우선순위 순) + select_log (후보마다 선택·탈락 이유)."""
    notices = state["notices"]
    gifts = [n for n in notices if n["category"] == "notice"]
    others = [n for n in notices if n["category"] != "notice"]
    log = [_log(n, True, "선물·보상 공지: 규칙상 항상 포함") for n in gifts[:MAX_PICKS]]
    log += [_log(n, False, f"자리 초과(최대 {MAX_PICKS}건)") for n in gifts[MAX_PICKS:]]
    k = MAX_PICKS - len(gifts)
    if k <= 0 or not others:
        log += [_log(n, False, f"자리 초과(선물·보상 공지가 {MAX_PICKS}건을 채움)") for n in others]
        return {"selected": gifts[:MAX_PICKS], "select_log": log}

    by_id = {str(n["notice_id"]): n for n in others}
    picked: list[dict] = []
    for d in _ask_llm(others, k):  # LLM 출력은 믿지 않는다: 없는 id·중복은 버린다
        n = by_id.pop(str(d.notice_id), None)
        if not n:
            continue
        if d.pick and len(picked) < k:
            picked.append(n)
            log.append(_log(n, True, d.reason))
        elif d.pick:
            log.append(_log(n, False, f"자리 초과(LLM이 {k}건보다 많이 고름): {d.reason}"))
        else:
            log.append(_log(n, False, d.reason))
    log += [_log(n, False, "LLM 응답에 빠짐") for n in by_id.values()]
    picked = sorted(picked, key=lambda n: PRIORITY[n["category"]])  # 안정 정렬: LLM 순서 유지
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
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY가 비어 있습니다 (.env 확인)")
    out = select(collect({}))
    print(f"선별 {len(out['selected'])}건")
    print(format_log(out["select_log"]))
