"""비교용 입력 5개의 분업안과 정답표(data/inputs.json)를 검사한다.

    python check_inputs.py          문서와 정답표가 맞는지 검사한다
    python check_inputs.py --write  사람이 읽는 검토표(INPUTS.md)도 만든다
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

from check_cases import DATA, load, squeeze
from checklist import AI_ITEMS, ALWAYS, ITEMS, needs_ai_check

NAMES = {**ITEMS, **AI_ITEMS}
VERDICTS = {"미흡", "누락", "확인 필요", "권고"}


def check(row: dict, text: str, laws: dict) -> list:
    """정답표가 문서와 맞고, 점검할 항목을 하나도 빠뜨리지 않았는지 본다."""
    bad, body = [], squeeze(text)
    need = set(ITEMS) | (set(AI_ITEMS) if needs_ai_check(text, row["uses_ai"]) else set())
    flawed = {c for d in row["defects"] for c in d["codes"]}
    groups = [set(row["ok"]), flawed, set(row["open"]), set(row["na"])]
    counts = Counter(c for g in groups for c in g)
    bad += [f"정답이 없는 항목: {c}" for c in need - set(counts)]
    bad += [f"점검 대상이 아닌 항목: {c}" for c in set(counts) - need]
    bad += [f"정답이 둘 이상인 항목: {c}" for c, n in counts.items() if n > 1]
    bad += [f"항상 확인할 항목을 해당 없음으로 적었다: {c}" for c in set(row["na"]) & set(ALWAYS)]

    tasks = Counter(c for t in row["tasks"] for c in t["items"])
    bad += [f"과제가 없는 항목: {c}" for c in need - set(row["na"]) - set(tasks)]
    bad += [f"과제가 겹치는 항목: {c}" for c, n in tasks.items() if n > 1]
    bad += [f"해당 없는 항목을 과제에 넣었다: {c}" for c in set(tasks) & set(row["na"])]

    ids = [d["id"] for d in row["defects"]]
    if len(ids) != len(set(ids)):
        bad.append("문제 번호가 겹친다")
    for d in row["defects"]:
        bad += [f"{d['id']}: 문서에 없는 문장 — {q}" for q in d["quotes"] if squeeze(q) not in body]
        bad += [f"{d['id']}: 빠졌다고 했는데 문서에 있다 — {w}" for w in d["absent"] if squeeze(w) in body]
        bad += [f"{d['id']}: 없는 조문 — {b}" for b in d["basis"] if b not in laws]
        if d["verdict"] not in VERDICTS or (not d["basis"] and d["verdict"] != "권고"):
            bad.append(f"{d['id']}: 판정이나 근거가 잘못됐다")
    bad += [f"함정 문장이 문서에 없다 — {t['quote']}" for t in row["traps"] if squeeze(t["quote"]) not in body]
    return [f"{row['id']}: {b}" for b in bad]


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def table(rows: list, texts: dict) -> str:
    out = ["# 비교용 입력과 정답표", "",
           "`python check_inputs.py --write`로 [data/inputs.json](data/inputs.json)에서 만든 문서이다. 직접 고치지 않는다.", "",
           "다섯 회사는 모두 **가상 회사**이다. 실제 처리방침의 구조를 참고해 새로 썼고, 찾을 수 있는 문제를 일부러 넣었다. "
           "분업안과 정답표는 Claude가 초안을 썼다. 상태가 '확정'인 것은 사용자가 2026-12-30에 확정했고, '확정(검토 생략)'은 사용자가 내용을 검토하지 않고 정답으로 쓰기로 했다.", "",
           "| 입력 | 종류 | 글자 수 | AI 사용 답 | 나눈 과제 | 넣은 문제 | 상태 |", "|---|---|---|---|---|---|---|"]
    answer = {True: "예", False: "아니요", None: "모름"}
    for r in rows:
        out.append(f"| [{r['company']}](data/{r['file']}) | {r['kind']} | {len(texts[r['id']]):,} | {answer[r['uses_ai']]} | "
                   f"{len(r['tasks'])} | {len(r['defects'])} | {r['status']} |")
    for r in rows:
        out += ["", f"## {r['company']} ({r['kind']})", "", "### 분업안", "", "| 과제 | 볼 곳 | 확인할 항목 | 이렇게 나눈 이유 |", "|---|---|---|---|"]
        for t in r["tasks"]:
            out.append(f"| {t['name']} | {t['sections']} | {', '.join(NAMES[c]['name'] for c in t['items'])} | {cell(t['why'])} |")
        out += ["", "### 찾아야 할 문제", "", "| 번호 | 판정 | 종류 | 문제 | 이유 | 고치는 방법 |", "|---|---|---|---|---|---|"]
        for d in r["defects"]:
            out.append(f"| {d['id']} | {d['verdict']} | {d['kind']} | {cell(d['title'])} | {cell(d['reason'])} | {cell(d['fix'])} |")
        out += ["", "### 지적하면 틀린 것", ""]
        out += [f"- **{NAMES[t['code']]['name']}:** \"{t['quote']}\" → {t['reason']}" for t in r["traps"]]
        if r["open"]:
            out += ["", "### 채점하지 않는 것", ""] + [f"- **{NAMES[c]['name']}:** {why}" for c, why in r["open"].items()]
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    write = ap.parse_args().write
    rows, laws = load("inputs.json"), {r["id"]: r for r in load("law.json")}
    texts = {r["id"]: (DATA / r["file"]).read_text(encoding="utf-8") for r in rows}
    bad = [b for r in rows for b in check(r, texts[r["id"]], laws)]
    for r in rows:
        print(f"{r['company']}: {len(texts[r['id']]):,}자, 과제 {len(r['tasks'])}개, 문제 {len(r['defects'])}개, 함정 {len(r['traps'])}개, {r['status']}")
    print("\n".join(["문제:"] + bad) if bad else "문제 없음")
    if write and not bad:
        (Path(__file__).parent / "INPUTS.md").write_text(table(rows, texts), encoding="utf-8", newline="\n")
        print("INPUTS.md를 만들었다")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
