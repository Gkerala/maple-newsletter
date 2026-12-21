"""publish 노드: verify 통과본을 Discord 웹훅 embed로 발행. 기본은 dry-run(출력만)."""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
WEBHOOK_PREFIX = "https://discord.com/api/webhooks/"
MAX_EMBEDS = 10        # Discord: 메시지당 embed 10개
MAX_CHARS = 5800       # Discord: 메시지당 embed 글자 합 6000 (여유 200)
ATTRIBUTION = "Data based on NEXON Open API · 정확한 내용은 홈페이지 공지에서 최종 확인하세요"
BOT_NAME = "메이플 주간 소식"
BANNER_URL = "https://raw.githubusercontent.com/Gkerala/maple-newsletter/main/images/notice_banner.png"
LABEL = {"notice": ("🎁 선물·보상", 0xF1C40F), "event": ("🎉 이벤트", 0x2ECC71), "cashshop": ("🛒 캐시샵", 0x9B59B6)}


def _period(r: dict) -> str:
    """이벤트·캐시샵은 API 날짜를 그대로 쓰고, 없으면(선물 공지) report가 원문에서 뽑은 기간."""
    start = r.get("date_event_start") or r.get("date_sale_start")
    end = r.get("date_event_end") or r.get("date_sale_end")
    if start and end:
        return f"{start[:10].replace('-', '.')} ~ {end[:10].replace('-', '.')}"
    return r.get("period") or "공지 참고"


def to_embed(r: dict) -> dict:
    """카드 양식: 뉴스 종류(author) / 카드 이름(title) / 기간 / 요약 + 이미지."""
    label, color = LABEL.get(r["category"], ("📢 공지", 0x95A5A6))
    return {
        "author": {"name": label},
        "title": r["name"][:256],
        "url": r["url"],
        "description": (f"**기간** {_period(r)}\n{r['summary']}"
                        + (f"\n💡 {r['insight']}" if r.get("insight") else ""))[:1000],
        "color": color,
        # 이벤트·캐시샵은 공지 썸네일, 선물 공지는 썸네일이 없어서 안내사항 배너
        "image": {"url": r.get("thumbnail_url") or BANNER_URL},
    }


def _size(e: dict) -> int:
    return len(e["title"]) + len(e["description"]) + len(e["author"]["name"])


def build_payloads(verified: list[dict], today: str) -> list[dict]:
    """embed 10개·글자 합 한도에 맞춰 메시지 여러 개로 나눈다. 첫 메시지에 머리말과 출처 표기."""
    chunks, cur, size = [], [], 0
    for e in map(to_embed, verified):
        if cur and (len(cur) == MAX_EMBEDS or size + _size(e) > MAX_CHARS):
            chunks.append(cur)
            cur, size = [], 0
        cur.append(e)
        size += _size(e)
    if cur:
        chunks.append(cur)
    head = f"## 🍁 메이플스토리 주간 소식 ({today})\n" + (
        f"이번 주 챙길 소식 {len(verified)}건" if verified else "이번 주에는 새로 챙길 소식이 없습니다.")
    head += f"\n-# {ATTRIBUTION}"
    # 외부 공지 텍스트가 @everyone 같은 멘션을 울리지 않게 막는다
    no_ping = {"username": BOT_NAME, "allowed_mentions": {"parse": []}}
    if not chunks:
        return [{"content": head, **no_ping}]
    return [{**({"content": head} if i == 0 else {}), "embeds": c, **no_ping} for i, c in enumerate(chunks)]


def _post(url: str, payload: dict) -> None:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        # Discord(Cloudflare)는 urllib 기본 User-Agent를 막는다
        headers={"Content-Type": "application/json", "User-Agent": "maple-newsletter/1.0"})
    try:
        urllib.request.urlopen(req, timeout=15).close()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Discord 발행 실패: {e.code} {e.read()[:200]!r}") from e


def publish(state: dict) -> dict:
    payloads = build_payloads(state["verified"], datetime.now(KST).strftime("%Y-%m-%d"))
    # 발행은 PUBLISH=1일 때만. 그 외에는 dry-run (실수로 채널에 보내지 않게)
    if os.environ.get("PUBLISH") != "1":
        sys.stdout.reconfigure(encoding="utf-8")  # Windows 콘솔(cp949)은 이모지를 못 찍는다
        print(json.dumps(payloads, ensure_ascii=False, indent=2))
        return {"published": 0}
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not url.startswith(WEBHOOK_PREFIX):
        raise RuntimeError("DISCORD_WEBHOOK_URL이 비었거나 Discord 웹훅 주소가 아닙니다 (.env 확인)")
    # ponytail: 메시지 2~3개라 429 재시도 없음. 실패 시 예외로 멈추고 Actions 로그에 남긴다
    for p in payloads:
        _post(url, p)
    return {"published": len(payloads)}


if __name__ == "__main__":
    from collect import load_env
    from verify_node import verify

    load_env()
    if "--send" in sys.argv:
        os.environ["PUBLISH"] = "1"
    # 인자로 reports JSON을 주면 수집·작성을 건너뛰고 verify → publish만 (verify_node가 저장한 reports_last.json)
    path = next((a for a in sys.argv[1:] if a.endswith(".json")), "reports_last.json")
    reports = json.load(open(path, encoding="utf-8"))
    print(publish(verify({"reports": reports})))
