"""AI 에이전트 점검 항목의 근거 자료(data/guide.json)를 검사한다.

    python check_guide.py           항목표와 자료의 연결만 검사한다
    python check_guide.py --source  안내서를 공식 뷰어에서 다시 읽어 쪽, 의무·권고 구분, 구절을 대조한다
"""
import argparse
import html
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from check_cases import load, squeeze
from checklist import AI_ITEMS, ITEMS


def check_links(guide: dict, laws: dict, items: dict = AI_ITEMS) -> list:
    """항목표의 근거가 자료에 있고, 의무와 권고가 뒤섞이지 않았는지 본다."""
    rows, bad = {g["id"]: g for g in guide["items"]}, []
    for code, item in items.items():
        missing = [i for i in item["guide"] if i not in rows] + [i for i in item["basis"] if i not in laws]
        if missing:
            bad.append(f"{code}: 근거가 없다 {missing}")
            continue
        if item["base"] and item["base"] not in ITEMS:
            bad.append(f"{code}: 기본 항목이 없다")
        if item["level"] == "의무" and not item["basis"]:
            bad.append(f"{code}: 의무인데 법 조문이 없다")
        if item["level"] == "권고" and any(rows[i]["level"] == "의무" for i in item["guide"]):
            bad.append(f"{code}: 의무 근거를 권고로 적었다")
        if item["level"] == "의무" and any(rows[i]["level"] == "권고" for i in item["guide"]):
            bad.append(f"{code}: 권고 근거를 의무로 적었다")
    return bad


def check_page(row: dict, page: str) -> list:
    """안내서 한 쪽의 글과 자료를 대조한다."""
    text, quote, bad = squeeze(page), squeeze(row["evidence"]), []
    if quote not in text:
        bad.append(f"{row['id']}: {row['page']}쪽에 구절이 없다")
    if row["check"]:
        # 체크리스트의 번호 뒤에 처음 나오는 '의무'나 '권고'가 구분 칸이다. 문장 속의 "의무를"은 건너뛴다
        m = re.search(re.escape(row["check"]) + r"(?!\d).*?(의무|권고)(?=법|제|Ⅱ|시행령)", text)
        if not m or m.group(1) != row["level"]:
            bad.append(f"{row['id']}: 의무·권고 구분이 다르다")
    return bad


def get(url: str) -> tuple:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.geturl(), r.read().decode("utf-8", "replace")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", action="store_true")
    source = ap.parse_args().source
    guide = load("guide.json")
    bad = check_links(guide, {r["id"]: r for r in load("law.json")})
    if source:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(get(guide["url"])[0]).query)
        name, root = query["fn"][0], query["rs"][0]
        pages = sorted({g["page"] for g in guide["items"]})

        def read(page: int) -> str:
            xml = get(f"https://www.korea.kr{root}/{name}.files/{name}_{page + guide['viewer_offset']}.xml")[1]
            return html.unescape("".join(re.findall(r"<text [^>]*>(.*?)</text>", xml, flags=re.S)))

        with ThreadPoolExecutor(4) as pool:
            texts = dict(zip(pages, pool.map(read, pages)))
        for row in guide["items"]:
            bad += check_page(row, texts[row["page"]])
    levels = [i["level"] for i in AI_ITEMS.values()]
    print(f"AI 항목 {len(levels)}개(의무 {levels.count('의무')}, 권고 {levels.count('권고')}), "
          f"안내서 근거 {len(guide['items'])}건, 원문 대조 {'함' if source else '안 함'}")
    print("\n".join(["문제:"] + bad) if bad else "문제 없음")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
