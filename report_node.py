"""3단계 report: 선별된 공지 1건 → name(카드 이름) / period(기간) / summary(짧은 요약).

그래프에서는 Send로 공지마다 report_one을 따로(병렬) 부르고, 결과는 reports 목록에 모인다.
병렬 결과는 순서가 섞일 수 있어서 select 순위(rank)를 같이 넘긴다.
이벤트·캐시샵은 목록 API에 본문이 없어서 여기서 상세 본문을 가져온다(verify가 원문 대조에 쓴다).
이벤트·캐시샵은 내용 대부분이 세로로 아주 긴 이미지(876×9,579~56,023px)에 있다.
그대로 보내면 모델이 축소해서 글자를 못 읽으므로, 잘라서 LLM으로 글자를 옮겨 적고(OCR)
그 글을 원문 text에 붙인다. 그래야 verify도 같은 원문으로 대조할 수 있다.
"""
import base64
import io
import os
import urllib.parse
import urllib.request

from pydantic import BaseModel

from collect import fetch_detail_full

MODEL = "gpt-4.1-mini"
MAX_TEXT = 20000  # 이미지에서 옮긴 글까지 포함. 넘으면 앞부분만 보낸다
MIN_IMG_WIDTH = 400  # 장식용 작은 gif(261×34 등)는 건너뛴다
SLICE_H = 1600  # 이 높이씩 잘라 보낸다(가로 876px 그대로 읽히는 크기)
MAX_SLICES = 48  # ponytail: 공지 1건 이미지 조각 상한(가장 긴 공지 ≈ 35조각). 넘으면 뒤는 버린다
IMG_HOSTS = (".nexon.com",)  # 공지 본문이 가리키는 넥슨 이미지 서버만 받는다

OCR_PROMPT = """메이플스토리 공지 이미지 조각들이다(위에서 아래 순서).
이미지 속 글자를 순서대로 빠짐없이 옮겨 적어라. 표는 '항목: 값' 줄로 적는다.
기간·날짜·수치·아이템 이름은 보이는 그대로 적고, 보이지 않는 내용은 지어내지 않는다.
설명이나 요약 없이 옮긴 글만 출력한다."""

PROMPT = """너는 메이플스토리 주간 뉴스레터 기자다. 아래 공지 원문만 근거로 카드 하나를 쓴다.
카드에는 이미지가 함께 붙으므로 글은 아주 짧게, 게임 커뮤니티 정리글처럼 핵심만 쓴다.
- name: 카드 이름. 25자 이내. 공지 제목에서 [ ]·날짜·'안내' 같은 군더더기를 뺀 이름.
- period: 기간. 원문에 있는 수령·진행·판매 기간을 'YYYY.MM.DD ~ YYYY.MM.DD' 꼴로. 없으면 빈 문자열.
- summary: 1~2줄, 80자 이내 개조식(명사형 종결). 무엇을 하면 무엇을 받는지, 핵심 보상만.
- insight: 독자에게 어떤 의미인지 한 줄, 40자 이내. 원문 근거로만 (예: 수령 기간이 짧아 이번 주 안에 받아야 함 / 기간이 길어 급하지 않음 / 접속만 하면 받는 보상).
원문에 없는 날짜·수치·아이템은 절대 만들지 않는다. 모르면 쓰지 않는다.

분류: {category}
제목: {title}
원문:
{text}"""


class Report(BaseModel):
    name: str
    period: str
    summary: str
    insight: str


def _ask_llm(notice: dict, text: str) -> Report:
    from openai import OpenAI

    resp = OpenAI().responses.parse(
        model=MODEL,
        input=PROMPT.format(category=notice["category"], title=notice["title"], text=text),
        text_format=Report,
    )
    return resp.output_parsed


def _slices(url: str) -> list[str]:
    """이미지 1장 → SLICE_H 높이 조각들의 JPEG base64. 작은 장식 이미지는 []."""
    from PIL import Image

    host = urllib.parse.urlparse(url).hostname or ""
    if not url.startswith("https://") or not host.endswith(IMG_HOSTS):
        return []
    req = urllib.request.Request(url, headers={"User-Agent": "maple-newsletter"})
    with urllib.request.urlopen(req, timeout=30) as r:
        img = Image.open(io.BytesIO(r.read())).convert("RGB")
    if img.width < MIN_IMG_WIDTH:
        return []
    out = []
    for top in range(0, img.height, SLICE_H):
        buf = io.BytesIO()
        img.crop((0, top, img.width, min(top + SLICE_H, img.height))).save(buf, "JPEG", quality=85)
        out.append(base64.b64encode(buf.getvalue()).decode())
    return out


def _read_images(urls: list[str]) -> str:
    """공지 이미지의 글자를 LLM으로 옮겨 적는다. 읽을 이미지가 없으면 ""."""
    from openai import OpenAI

    pieces = [b for u in urls for b in _slices(u)][:MAX_SLICES]
    if not pieces:
        return ""
    content = [{"type": "input_text", "text": OCR_PROMPT}] + [
        {"type": "input_image", "image_url": f"data:image/jpeg;base64,{b}", "detail": "high"}
        for b in pieces
    ]
    resp = OpenAI().responses.create(model=MODEL, input=[{"role": "user", "content": content}])
    return resp.output_text.strip()


def report_one(state: dict) -> dict:
    """Send 대상 노드. {"notice": 공지, "rank": 순위} → {"reports": [작성본 1건]}."""
    n = state["notice"]
    try:
        return {"reports": [_write(n, state["rank"])]}
    except Exception as e:  # API·LLM 실패 한 건이 실행 전체를 멈추지 않게, verify가 반려로 넘긴다
        return {"reports": [{**n, "rank": state["rank"], "name": n["title"], "error": repr(e)[:200]}]}


def _write(n: dict, rank: int) -> dict:
    text = n.get("text")
    if not text:  # 선물 공지는 collect가 붙인 글(표)로 충분, 나머지는 이미지까지 읽는다
        texts = []
        for p in n.get("parts") or [n]:  # parts = select가 한 카드로 묶은 공지들
            t, images = fetch_detail_full(p["category"], p["notice_id"])
            if ocr := _read_images(images):
                t += "\n[이미지 내용]\n" + ocr
            texts.append(f"[{p['title']}]\n{t}" if "parts" in n else t)
        text = "\n\n".join(texts)
    text = text[:MAX_TEXT]
    r = _ask_llm(n, text)
    return {**n, "text": text, "rank": rank, **r.model_dump()}


def run_reports(selected: list[dict]) -> list[dict]:
    """그래프 연결 전 임시 실행기: 선별 공지 전부 report_one → rank 순 목록."""
    from concurrent.futures import ThreadPoolExecutor

    # ponytail: 그래프 연결 전 임시 병렬 실행. 넥슨 API 초당 5건 제한이라 4개씩만
    with ThreadPoolExecutor(4) as pool:
        outs = pool.map(report_one, [{"notice": n, "rank": i} for i, n in enumerate(selected)])
    return sorted((r for o in outs for r in o["reports"]), key=lambda r: r["rank"])


if __name__ == "__main__":
    from collect import collect, load_env
    from select_node import select

    load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY가 비어 있습니다 (.env 확인)")
    for r in run_reports(select(collect({}))["selected"]):
        print(f"\n[{r['category']}] {r['name']} | {r['period']}\n  {r['summary']}\n  💡 {r['insight']}")
