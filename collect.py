"""1단계 collect: NEXON Open API 공지 4종에서 최근 공지를 모은다. (크롤링 없음)"""
import json
import os
import time
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

BASE = "https://open.api.nexon.com/maplestory/v1"
KST = timezone(timedelta(hours=9))
DEFAULT_SINCE_HOURS = 24 * 7  # 매주 목요일 18:00 KST 한 번 실행: 지난 실행 이후 1주일치
# 일반 공지는 선물·보상 지급 공지만 남긴다: 수령 기간(기한)과 지급 아이템 표가 둘 다 있어야 한다.
# 예) "SELECTION 쇼케이스 선물지급 안내", "썬데이 메이플 오류 사과 보상"
CLAIM_PERIOD = re.compile(r"수령(기간|기한)")
ITEM_TABLE = "아이템\n수량"  # 지급 아이템 표의 머리글(아이템 | 수량 | 유효 기간 | 교환 여부)
CALL_GAP_SEC = 0.25  # 개발 키 초당 5건 제한

# 종류 → (경로, 응답 배열 이름). 업데이트 공지는 이벤트 공지와 겹쳐서 뺐다.
SOURCES = {
    "notice": ("/notice", "notice"),
    "event": ("/notice-event", "event_notice"),
    "cashshop": ("/notice-cashshop", "cashshop_notice"),
}


def _get(path: str, params: dict | None = None) -> dict:
    key = os.environ.get("NEXON_API_KEY", "").strip()
    if not key:
        raise RuntimeError("NEXON_API_KEY가 비어 있습니다 (.env 확인)")
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"x-nxopen-api-key": key})
    time.sleep(CALL_GAP_SEC)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"NEXON API {path} 실패: {e.code} {e.read()[:200]!r}") from e


class _TextOnly(HTMLParser):
    BLOCKS = {"p", "div", "br", "li", "tr", "td", "th", "h1", "h2", "h3", "h4"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.images: list[str] = []  # 이벤트·캐시샵은 내용 대부분이 이미지에 있다

    def handle_starttag(self, tag, attrs):
        if tag == "img" and (src := dict(attrs).get("src")):
            self.images.append(src)
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def parse_html(html: str) -> tuple[str, list[str]]:
    """공지 본문 HTML → (글자만, 이미지 주소 목록)."""
    p = _TextOnly()
    p.feed(html)
    lines = (" ".join(line.split()) for line in "".join(p.parts).splitlines())
    return "\n".join(line for line in lines if line), p.images


def html_to_text(html: str) -> str:
    return parse_html(html)[0]


def is_recent(date_str: str, now: datetime, since_hours: int) -> bool:
    return now - datetime.fromisoformat(date_str) <= timedelta(hours=since_hours)


def fetch_detail_full(category: str, notice_id: str) -> tuple[str, list[str]]:
    """공지 상세 본문 (글자, 이미지 주소). 상세 경로는 종류마다 다르다(/notice-event/detail 등)."""
    path = SOURCES[category][0] + "/detail"
    return parse_html(_get(path, {"notice_id": notice_id})["contents"])


def fetch_detail(category: str, notice_id: str) -> str:
    return fetch_detail_full(category, notice_id)[0]


def is_gift_notice(text: str) -> bool:
    """수령 기간과 지급 아이템 표가 함께 있는 공지(선물·보상 지급)인지."""
    return bool(CLAIM_PERIOD.search(text.replace(" ", ""))) and ITEM_TABLE in text


def collect(state: dict) -> dict:
    """LangGraph 노드. 최근 since_hours 안의 공지 목록을 종류 표시와 함께 돌려준다."""
    since = state.get("since_hours", DEFAULT_SINCE_HOURS)
    now = datetime.now(KST)
    notices = []
    for category, (path, array_name) in SOURCES.items():
        for item in _get(path)[array_name]:
            if not is_recent(item["date"], now, since):
                continue
            if category == "notice":
                text = fetch_detail(category, item["notice_id"])
                if not is_gift_notice(text):
                    continue
                item = {**item, "text": text}
            notices.append({**item, "category": category})
    return {"notices": notices}


def load_env(path: str = ".env") -> None:
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            k, sep, v = line.strip().partition("=")
            if sep and v:
                os.environ.setdefault(k, v)


if __name__ == "__main__":
    load_env()
    result = collect({})["notices"]
    print(f"최근 {DEFAULT_SINCE_HOURS}시간 공지 {len(result)}건")
    for n in result:
        print(f"  [{n['category']}] {n['date']} {n['title']}")
