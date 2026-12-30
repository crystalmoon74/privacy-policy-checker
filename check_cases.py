"""사례(data/cases.json)와 법정 금액(data/penalties.json) 자료를 검사한다.

    python check_cases.py           형식과 자료끼리의 연결만 검사한다
    python check_cases.py --source  공식 결정문을 다시 받아 번호, 날짜, 회사명, 금액, 인용문을 대조한다
"""
import argparse
import html
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from checklist import ISSUE_CODES

DATA = Path(__file__).parent / "data"
SCOPES = {"이 위반만", "다른 위반과 합계", "다른 위반의 금액"}
KEYS = {"id", "date", "respondent", "sector", "issues", "violation", "facts", "articles", "sanctions",
        "order", "quote", "note", "url", "checked"}


def load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


def check_format(cases: list, penalties: list, laws: dict) -> list:
    bad = []
    ids = [c.get("id") for c in cases]
    bad += [f"사례 번호가 겹친다: {i}" for i in {i for i in ids if ids.count(i) > 1}]
    for c in cases:
        who = c.get("id", "?")
        if set(c) != KEYS:
            bad.append(f"{who}: 칸이 다르다 {set(c) ^ KEYS}")
            continue
        for key in ("respondent", "facts", "quote", "issues", "articles", "sanctions"):
            if not c[key]:
                bad.append(f"{who}: {key}가 비었다")
        if set(c["issues"]) - ISSUE_CODES:
            bad.append(f"{who}: 모르는 위반 유형 {set(c['issues']) - ISSUE_CODES}")
        if not c["url"].startswith("https://www.law.go.kr/"):
            bad.append(f"{who}: 공식 출처가 아니다")
        for key in ("date", "checked"):
            date.fromisoformat(c[key])
        for s in c["sanctions"]:
            # 금액이 있으면 어느 위반의 금액인지 반드시 밝힌다
            if s["amount"] is not None and (s["amount"] <= 0 or s["scope"] not in SCOPES):
                bad.append(f"{who}: {s['type']} 금액이나 범위가 잘못됐다")
    for p in penalties:
        name = f"{p['law']} {p['clause']}"
        law = laws.get(p["law"])
        if not law:
            bad.append(f"{name}: 조문이 없다")
            continue
        if p["limit"] not in law["text"].split("\n")[0]:
            bad.append(f"{name}: 상한 문구가 조문에 없다")
        if not any(line.startswith(p["clause"]) for line in law["text"].split("\n")):
            bad.append(f"{name}: 호가 없다")
        if set(p["issues"]) - ISSUE_CODES:
            bad.append(f"{name}: 모르는 위반 유형")
        if p["first_offence"] and p["first_offence"]["case"] not in ids:
            bad.append(f"{name}: 기준금액의 근거 사례가 없다")
    return bad


def check_source(case: dict, page: str, extra: list = ()) -> list:
    """공식 결정문 본문(page)과 자료를 대조한다."""
    text, bad = squeeze(page), []
    if f"제{case['id']}호" not in text:
        bad.append("의결번호")
    y, m, d = map(int, case["date"].split("-"))
    if f"의결연월일:{y}.{m}.{d}." not in text:
        bad.append("의결일")
    if case["respondent"] != "비공개" and squeeze(case["respondent"]) not in text:
        bad.append("회사명")
    for s in case["sanctions"]:
        if s["amount"] is not None and f"{s['amount']:,}원" not in text:
            bad.append(f"{s['type']} {s['amount']:,}원")
    bad += [f"인용문: {q[:25]}…" for q in [case["quote"], *extra] if squeeze(q) not in text]
    return [f"{case['id']}: 원문에 없다 — {b}" for b in bad]


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        page = r.read().decode("utf-8", "replace")
    return html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>", "", page, flags=re.S)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", action="store_true")
    source = ap.parse_args().source
    cases, penalties = load("cases.json"), load("penalties.json")
    laws = {r["id"]: r for r in load("law.json")}
    bad = check_format(cases, penalties, laws)
    if source:
        # 공공 사이트에 부담을 주지 않게 한 번에 4건까지만 받는다
        with ThreadPoolExecutor(4) as pool:
            pages = list(pool.map(fetch, [c["url"] for c in cases]))
        for c, page in zip(cases, pages):
            extra = [p["first_offence"]["quote"] for p in penalties if p["first_offence"] and p["first_offence"]["case"] == c["id"]]
            bad += check_source(c, page, extra)
    count = {i: sum(i in c["issues"] for c in cases) for i in sorted(ISSUE_CODES)}
    print(f"사례 {len(cases)}건, 법정 금액 {len(penalties)}건, 원문 대조 {'함' if source else '안 함'}")
    print("유형별:", ", ".join(f"{k} {v}" for k, v in count.items() if v))
    print("사례가 없는 유형:", ", ".join(k for k, v in count.items() if not v))
    print("\n".join(["문제:"] + bad) if bad else "문제 없음")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
