"""에이전트 팀과 단일 에이전트를 비교한다.

    python compare.py run        입력을 두 방식으로 실행한다(모델과 Tavily 사용량이 든다)
    python compare.py score      저장된 실행 기록을 채점해 표와 읽기용 문서를 만든다
    python compare.py score 1    팀을 고치기 전인 1차 비교를 다시 채점한다

1차는 output/compare/, 팀을 고친 뒤의 2차는 output/compare2/ 에 있다.
"""
import csv
import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from check_cases import DATA, load
from checks import link_problems, plain

ROOT = Path(__file__).parent
FOLDERS = {"1": ROOT / "output" / "compare", "2": ROOT / "output" / "compare2"}
RUNS = FOLDERS["2"]
REPEAT = 3
READ = 2   # 직접 읽을 실행 번호. 결과를 보기 전에 정했다


# ── 채점 ──────────────────────────────────────────────────────

def matches(card: dict, defect: dict) -> bool:
    """항목이 같고, 결과의 글이 그 문제를 말하며, 같은 문장을 가리키면 찾은 것으로 본다."""
    if not set(card["codes"]) & set(defect["codes"]):
        return False
    if not re.search(defect["sign"], " ".join([card["title"], card["reason"], card["fix"]])):
        return False
    if defect["any_quote"]:
        return True
    mine, theirs = [plain(q) for q in card["quotes"]], [plain(q) for q in defect["quotes"]]
    return any(a in b or b in a for a in mine for b in theirs)


def score(row: dict, run: dict, doc: str) -> dict:
    cards, found, same = run["result"]["problems"], set(), 0
    hits = [[d for d in row["defects"] if matches(c, d)] for c in cards]
    for c, ds in zip(cards, hits):
        for d in ds:
            if c["verdict"] != "확인 필요":   # 단정하지 않은 것은 찾은 것으로 세지 않는다
                found.add(d["id"])
    same = sum(any(d in ds and c["verdict"] == d["verdict"] for c, ds in zip(cards, hits)) for d in row["defects"])
    extra = [c for c, ds in zip(cards, hits) if not ds and not set(c["codes"]) <= set(row["open"])]
    quotes = [q for f in run["raw_findings"] for q in f["quotes"]]
    links = [l for l in run["raw_links"]]
    good = [l for l in links if not link_problems(l, run["codes"], run["web_rows"])]
    return {"found": sorted(found), "missed": sorted({d["id"] for d in row["defects"]} - found), "same_verdict": same,
            "wrong": [c for c in extra if c["verdict"] != "확인 필요"], "ask": [c for c in extra if c["verdict"] == "확인 필요"],
            "quotes": len(quotes), "quotes_ok": sum(plain(q) in plain(doc) for q in quotes),
            "links": len(links), "links_ok": len(good), "cards": len(cards)}


# ── 실행 ──────────────────────────────────────────────────────

def path(kind: str, name: str, n: int) -> Path:
    return RUNS / f"{kind}-{name}-{n}.json"


def slim(kind: str, out: dict) -> dict:
    """두 방식의 기록을 같은 모양으로 만든다. raw 는 코드가 거르기 전의 결과이다."""
    if kind == "single":
        return out
    cases = [d for d in out["drafts"] if d["kind"] == "cases"]
    return {**out, "raw_findings": [f for d in out["drafts"] for f in d.get("findings", [])],
            "raw_links": [l for d in cases for l in d["links"]], "codes": cases[-1]["codes"], "web_rows": cases[-1]["web_rows"]}


def run_one(kind: str, row: dict, n: int) -> None:
    from baseline import run_single
    from graph import MODEL, run_team
    p = path(kind, row["id"], n)
    if p.exists():
        return
    doc = (DATA / row["file"]).read_text(encoding="utf-8")
    if kind == "team":
        out = run_team(doc, row["uses_ai"])
    else:   # 같은 번호의 팀 실행이 실제로 쓴 횟수를 상한으로 준다
        out = run_single(doc, row["uses_ai"], json.loads(path("team", row["id"], n).read_text(encoding="utf-8"))["stats"]["calls"])
    p.write_text(json.dumps({**slim(kind, out), "model": MODEL}, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(kind, row["id"], n, out["stats"], flush=True)


def run_all(rows: list) -> None:
    RUNS.mkdir(parents=True, exist_ok=True)
    def pair(job):   # 단일의 상한은 같은 번호의 팀 실행에서 나오므로 팀을 먼저 돌린다
        for kind in ("team", "single"):
            run_one(kind, *job)
    jobs = [(r, n) for n in range(1, REPEAT + 1) for r in sorted(rows, key=lambda r: -(DATA / r["file"]).stat().st_size)]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(pair, jobs))


# ── 표와 읽기용 문서 ───────────────────────────────────────────

def table(rows: list) -> list:
    out = []
    for r in rows:
        doc = (DATA / r["file"]).read_text(encoding="utf-8")
        for kind in ("team", "single"):
            for n in range(1, REPEAT + 1):
                run = json.loads(path(kind, r["id"], n).read_text(encoding="utf-8"))
                s, st = score(r, run, doc), run["stats"]
                out.append({"input": r["id"], "kind": kind, "run": n, "found": len(s["found"]), "total": len(r["defects"]),
                            "missed": " ".join(s["missed"]), "same_verdict": s["same_verdict"], "wrong": len(s["wrong"]), "ask": len(s["ask"]),
                            "quotes_ok": s["quotes_ok"], "quotes": s["quotes"], "links_ok": s["links_ok"], "links": s["links"],
                            "calls": sum(st["calls"].values()), "tavily": st["tavily"], "seconds": st["seconds"],
                            "tokens_in": st["tokens_in"], "tokens_out": st["tokens_out"], "_s": s})
    return out


def card_text(c: dict) -> str:
    lines = [f"- **{c['verdict']} · {c['title']}**", f"  - 이유: {c['reason']}", f"  - 보완: {c['fix']}"]
    if c["quotes"]:
        lines.insert(1, f"  - 인용: \"{c['quotes'][0]}\"" + (f" 외 {len(c['quotes']) - 1}개" if len(c["quotes"]) > 1 else ""))
    return "\n".join(lines)


def reading(rows: list) -> None:
    """어느 쪽이 팀인지 가리고 나란히 놓는다. 순서는 정해진 씨앗으로 섞는다."""
    rng, key = random.Random(20261230 if RUNS == FOLDERS["1"] else 20261231), ["# 가린 이름의 정답", "", "먼저 [READING.md](READING.md)를 읽고 고른 뒤에 연다.", ""]
    out = ["# 두 결과물 읽고 판단하기", "",
           f"같은 처리방침을 두 방식으로 점검한 결과이다(입력마다 {READ}번째 실행). 어느 쪽이 에이전트 팀인지는 가렸다. "
           "정답은 KEY.md에 있으니 고른 뒤에 연다.", "",
           "볼 것: 중요한 문제를 놓치지 않았는가, 틀린 지적이 있는가, 고칠 방법이 분명한가, 읽기 쉬운가."]
    for r in rows:
        pair = ["team", "single"]
        rng.shuffle(pair)
        out += ["", f"## {r['company']} ({r['kind']})", "", f"원문: [{r['id']}.txt](../../data/{r['file']}) · 정답표: [INPUTS.md](../../INPUTS.md)"]
        for label, kind in zip("가나", pair):
            res = json.loads(path(kind, r["id"], READ).read_text(encoding="utf-8"))["result"]
            key.append(f"- {r['company']} 결과 {label}: {'에이전트 팀' if kind == 'team' else '단일 에이전트'}")
            out += ["", f"### 결과 {label} · {len(res['problems'])}개", "", res["summary"], ""] + [card_text(c) for c in res["problems"]]
        out += ["", "판단은 [JUDGMENT.md](JUDGMENT.md)에 적는다."]
    (RUNS / "READING.md").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    (RUNS / "KEY.md").write_text("\n".join(key) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    global RUNS
    rows = load("inputs.json")
    if sys.argv[1:] == ["run"]:
        return run_all(rows)
    RUNS = FOLDERS[sys.argv[2] if len(sys.argv) > 2 else "2"]
    rows = [r for r in rows if path("single", r["id"], REPEAT).exists()]
    data = table(rows)
    with open(RUNS.with_suffix(".csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, [k for k in data[0] if k != "_s"], extrasaction="ignore")
        w.writeheader()
        w.writerows(data)
    reading(rows)
    print("입력 방식 | 찾음(실행별) | 판정 일치 | 정답표에 없는 지적 | 확인 요청 | 인용 | 사례 연결 | 호출 | 초 | 토큰 입력/출력")
    for r in rows:
        for kind in ("team", "single"):
            d = [x for x in data if x["input"] == r["id"] and x["kind"] == kind]
            m = lambda k: round(mean(x[k] for x in d), 1)
            print(r["id"], kind, "|", [x["found"] for x in d], "/", d[0]["total"], "|", m("same_verdict"), "|", [x["wrong"] for x in d], "|", [x["ask"] for x in d], "|",
                  f"{sum(x['quotes_ok'] for x in d)}/{sum(x['quotes'] for x in d)}", "|", f"{sum(x['links_ok'] for x in d)}/{sum(x['links'] for x in d)}",
                  "|", m("calls"), "|", m("seconds"), "|", m("tokens_in"), "/", m("tokens_out"), "| 놓침", [x["missed"] for x in d])


if __name__ == "__main__":
    main()
