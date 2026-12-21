"""publish 노드 검사: Discord 한도, 출처 표기, 빈 입력, dry-run 시 네트워크 미사용."""
import os

import publish_node
from publish_node import ATTRIBUTION, build_payloads, publish


def fake(i, cat="event", n=400):
    return {"title": f"원문{i}", "url": f"https://maplestory.nexon.com/News/Event/{i}", "category": cat,
            "name": "제" * 300, "period": "", "summary": "요" * n}


# 한도: 메시지당 embed 10개 이하, 글자 합 6000 이하, title 256 이하
payloads = build_payloads([fake(i) for i in range(25)], "2026-12-24")
assert sum(len(p["embeds"]) for p in payloads) == 25
for p in payloads:
    assert len(p["embeds"]) <= 10
    assert sum(publish_node._size(e) for e in p["embeds"]) <= 6000
    assert all(len(e["title"]) <= 256 for e in p["embeds"])
    assert p["allowed_mentions"] == {"parse": []}
    assert p["username"] == "메이플 주간 소식"
# 출처 표기와 머리말은 첫 메시지에만
assert ATTRIBUTION in payloads[0]["content"] and "content" not in payloads[1]
assert "25건" in payloads[0]["content"]

# 카테고리별 라벨
gift = build_payloads([{**fake(0, "notice"), "period": "2026.12.18 ~ 2026.12.24"}], "d")[0]["embeds"][0]
assert gift["author"]["name"].startswith("🎁")
# 선물 공지: 썸네일이 없어 안내사항 배너, 기간은 report가 뽑은 값
assert gift["image"]["url"] == publish_node.BANNER_URL and "2026.12.18 ~ 2026.12.24" in gift["description"]
# 이벤트: 공지 썸네일, 기간은 API 날짜
ev = build_payloads([{**fake(0), "thumbnail_url": "https://t/x.png", "date_event_start": "2026-12-17T09:00+09:00",
                      "date_event_end": "2027-03-18T23:59+09:00"}], "d")[0]["embeds"][0]
assert ev["image"]["url"] == "https://t/x.png" and "2026.12.17 ~ 2027.03.18" in ev["description"]

# 빈 입력: 소식 없음 안내 한 건 (출처 표기 포함)
empty = build_payloads([], "d")
assert len(empty) == 1 and "없습니다" in empty[0]["content"] and ATTRIBUTION in empty[0]["content"]

# dry-run(기본): 네트워크 호출 없음
calls = []
publish_node._post = lambda url, p: calls.append(p)
os.environ.pop("PUBLISH", None)
assert publish({"verified": [fake(0)]}) == {"published": 0} and calls == []

# 발행 모드: 웹훅 주소 검사 후 메시지 수만큼 전송
os.environ.update(PUBLISH="1", DISCORD_WEBHOOK_URL="https://example.com/x")
try:
    publish({"verified": [fake(0)]})
    raise AssertionError("잘못된 주소를 통과시킴")
except RuntimeError:
    pass
os.environ["DISCORD_WEBHOOK_URL"] = "https://discord.com/api/webhooks/1/abc"
assert publish({"verified": [fake(i) for i in range(12)]}) == {"published": len(calls)} and len(calls) >= 2
print("ok")

# 인사이트가 있으면 💡 줄, 없으면 생략
assert "💡 이번 주 안에" in build_payloads([{**fake(0), "insight": "이번 주 안에"}], "d")[0]["embeds"][0]["description"]
assert "💡" not in build_payloads([fake(0)], "d")[0]["embeds"][0]["description"]
