"""report 노드 검사: LLM·상세 API·이미지 받기는 가짜로 바꾼다. 실행: python test_report.py"""
import base64
import io
import urllib.request

from PIL import Image

import report_node

fetched, ocr_calls = [], []
report_node.fetch_detail_full = lambda cat, nid: fetched.append(nid) or ("본문" * 20000, ["https://lwi.nexon.com/a.png"])
real_read_images = report_node._read_images
report_node._read_images = lambda urls: ocr_calls.append(urls) or "기간: 12/18~12/24"
seen = {}
def fake_llm(notice, text):
    seen[notice["notice_id"]] = text
    return report_node.Report(name="h", period="p", summary="s", insight="i")
report_node._ask_llm = fake_llm

# 1) 선물 공지는 collect가 붙인 본문을 그대로 쓰고 상세 API·이미지 읽기를 부르지 않는다
gift = {"notice_id": "g1", "category": "notice", "title": "선물", "text": "수령 기간 ..."}
out = report_node.report_one({"notice": gift, "rank": 0})["reports"]
assert fetched == [] and ocr_calls == [] and seen["g1"] == "수령 기간 ...", (fetched, seen)
assert out == [{**gift, "rank": 0, "name": "h", "period": "p", "summary": "s", "insight": "i"}], out

# 2) 이벤트는 본문+이미지를 가져오고, 긴 본문은 MAX_TEXT로 자른다. 순위(rank)는 그대로 전달
ev = {"notice_id": "e1", "category": "event", "title": "이벤트"}
r = report_node.report_one({"notice": ev, "rank": 3})["reports"][0]
assert fetched == ["e1"] and ocr_calls == [["https://lwi.nexon.com/a.png"]], (fetched, ocr_calls)
assert len(seen["e1"]) == report_node.MAX_TEXT == len(r["text"])
assert r["rank"] == 3 and "text" not in ev  # 입력 공지는 바꾸지 않는다

# 3) 본문이 짧으면 이미지에서 옮긴 글이 원문 뒤에 붙는다(verify가 같은 글로 대조)
report_node.fetch_detail_full = lambda cat, nid: ("짧은 본문", ["https://lwi.nexon.com/a.png"])
r = report_node.report_one({"notice": ev, "rank": 1})["reports"][0]
assert r["text"] == "짧은 본문\n[이미지 내용]\n기간: 12/18~12/24", r["text"]

# 4) _slices: 긴 이미지는 SLICE_H씩 자르고, 작은 장식 이미지와 넥슨 밖 주소는 건너뛴다
def png(w, h):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()
class FakeResp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass
sizes = {"https://lwi.nexon.com/long.png": (876, 4000), "https://lwi.nexon.com/deco.gif": (261, 34)}
urllib.request.urlopen = lambda req, timeout: FakeResp(png(*sizes[req.full_url]))
pieces = report_node._slices("https://lwi.nexon.com/long.png")
assert len(pieces) == 3, len(pieces)  # 1600 + 1600 + 800
assert Image.open(io.BytesIO(base64.b64decode(pieces[2]))).size == (876, 800)
assert report_node._slices("https://lwi.nexon.com/deco.gif") == []
assert report_node._slices("https://evil.example.com/x.png") == []
assert real_read_images([]) == ""  # 읽을 이미지가 없으면 LLM을 부르지 않는다

print("ok")

# 상세·LLM 호출이 실패해도 예외 대신 error 표시가 붙은 카드가 나온다 (verify가 반려로 처리)
def fail(*a):
    raise TimeoutError("api")
report_node.fetch_detail_full = fail
r = report_node.report_one({"notice": ev, "rank": 2})["reports"][0]
assert r["rank"] == 2 and "TimeoutError" in r["error"] and r["name"] == ev["title"]
print("ok: 실패 폴백")
