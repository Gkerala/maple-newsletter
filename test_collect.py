"""네트워크 없이 도는 collect 자체 검사: python test_collect.py"""
from datetime import datetime

import collect
from collect import KST, html_to_text, is_recent

html = '<div style="font-family: &quot;맑은 고딕&quot;"><p style="x">점검   안내</p><p>보상: <b>메소</b></p></div>'
assert html_to_text(html) == "점검 안내\n보상: 메소", html_to_text(html)

now = datetime(2026, 12, 21, 7, 30, tzinfo=KST)
assert is_recent("2026-12-20T08:00+09:00", now, 24)
assert not is_recent("2026-12-20T07:00+09:00", now, 24)
# 일반 공지는 본문에 "보상"이 있을 때만 남고, 업데이트 공지는 부르지 않는다
fake = {
    "/notice": {"notice": [{"notice_id": "1", "date": "2026-12-20T08:00+09:00"},
                           {"notice_id": "2", "date": "2026-12-20T08:00+09:00"}]},
    "/notice-event": {"event_notice": []},
    "/notice-cashshop": {"cashshop_notice": []},
}
bodies = {"1": "<p>■ 수령 기간 : 12/20 ~ 12/26</p><table><tr><td>아이템</td><td>수량</td></tr><tr><td>솔 에르다</td><td>3</td></tr></table>",
          "2": "<p>■ 수령 대상 : 신고 보상제 안내</p>"}  # 보상이란 말만 있고 수령 기간·아이템 표가 없음
collect._get = lambda path, params=None: (
    {"contents": bodies[params["notice_id"]]} if path == "/notice/detail" else fake[path])
got = collect.collect({"since_hours": 10_000})["notices"]
assert [n["notice_id"] for n in got] == ["1"] and "솔 에르다" in got[0]["text"], got
print("ok")
