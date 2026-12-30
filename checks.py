"""모델이 낸 결과를 코드로 검사한다. 여기에서는 모델을 부르지 않는다."""
import re

from check_cases import squeeze
from checklist import AI_ITEMS, ALWAYS, CONDITIONAL, ITEMS
from tools import CASES, LAWS, PENALTIES, base_issue

NAMES = {**ITEMS, **AI_ITEMS}
VERDICTS = ["누락", "미흡", "확인 필요", "권고", "충족", "해당 없음"]   # 앞쪽이 더 중요하다
PROBLEMS = {"누락", "미흡", "확인 필요"}
MAX_TASKS = 8
# 웹 결과를 연결하려면 근거 문장에 이 말이 있어야 한다
WEB_WORDS = {"cookies": "쿠키|자동\\s*수집", "sensitive": "민감\\s*정보", "pseudonym": "가명", "security": "안전\\s*(?:성|조치)",
             "overseas_direct": "국외|해외", "domestic_agent": "국내\\s*대리인"}
MONEY = re.compile(r"\d[\d,.]*\s*(?:조|억|천만|백만|만|천)?\s*(?:\d[\d,]*\s*(?:천만|백만|만|천)?\s*)?원(?![가-힣]*칙)")
HEADING = re.compile(r"^\s*(?:제\s*\d+\s*조(?:의\s*\d+)?\b.*|\d{1,2}\.\s+\S.*|#{1,4}\s+\S.*)$")


# ── 문서 나누기 ────────────────────────────────────────────────

def plain(text: str) -> str:
    """띄어쓰기와 따옴표 모양이 달라도 같은 글로 본다."""
    return squeeze(text).translate(str.maketrans("“”‘’", "\"\"''"))


def split_sections(text: str, limit: int = 3000) -> list:
    """제목마다 문서를 나눈다. 제목이 없으면 문단을 모아 limit 자 안팎으로 나눈다."""
    lines = text.strip().split("\n")
    heads = [i for i, l in enumerate(lines) if HEADING.match(l) and len(l) <= 60]
    # 목차의 줄은 뒤에 같은 제목이 다시 나오므로 뺀다
    later = [i for i in heads if not any(plain(lines[i]) == plain(lines[j]) for j in heads if j > i)]
    if len(later) >= 3:
        cuts = sorted({0, *later})
        parts = ["\n".join(lines[a:b]).strip() for a, b in zip(cuts, cuts[1:] + [len(lines)])]
    else:
        parts = [""]
        for line in lines:
            if parts[-1] and len(parts[-1]) + len(line) > limit:
                parts.append("")
            parts[-1] += line + "\n"
    parts = [p.strip() for p in parts if p.strip()]
    return [{"id": f"S{i}", "title": p.split("\n")[0][:60], "text": p} for i, p in enumerate(parts)]


# ── 기획 ──────────────────────────────────────────────────────

def fix_plan(tasks: list, na: list, sections: list, ai: bool) -> tuple:
    """코디네이터가 빠뜨리거나 겹치게 나눈 항목을 바로잡는다. (과제, 해당 없음, 고친 내용)을 준다."""
    allowed = set(ITEMS) | (set(AI_ITEMS) if ai else set())
    known, seen, notes, out = {s["id"] for s in sections}, set(), [], []
    for t in tasks:
        items = []
        for c in t["items"]:
            if c not in allowed:
                notes.append(f"없는 항목을 뺐다: {c}")
            elif c in seen:
                notes.append(f"겹친 항목을 뺐다: {c}")
            else:
                seen.add(c)
                items.append(c)
        if items:
            ids = [s for s in dict.fromkeys(t["sections"]) if s in known]
            out.append({**t, "items": items, "sections": ids or [s["id"] for s in sections]})
    skipped = {}
    for n in na:
        if n["code"] in CONDITIONAL and n["code"] not in seen:
            skipped[n["code"]] = n
        elif n["code"] not in seen:
            notes.append(f"해당 없음으로 둘 수 없는 항목: {n['code']}")
    left = [c for c in NAMES if c in allowed - seen - set(skipped)]
    if left:
        notes.append(f"빠진 항목을 과제로 만들었다: {', '.join(left)}")
        out.append({"name": "빠진 항목 점검", "items": left, "sections": [s["id"] for s in sections],
                    "brief": "코디네이터가 빠뜨린 항목이다. 문서 전체에서 찾는다."})
    while len(out) > MAX_TASKS:   # 가장 뒤의 두 과제를 합친다
        b, a = out.pop(), out.pop()
        out.append({"name": f"{a['name']} / {b['name']}", "items": a["items"] + b["items"],
                    "sections": list(dict.fromkeys(a["sections"] + b["sections"])), "brief": f"{a['brief']}\n{b['brief']}"})
        notes.append(f"과제가 {MAX_TASKS}개를 넘어 합쳤다: {out[-1]['name']}")
    unread = known - {s for t in out for s in t["sections"]}
    if unread:
        notes.append(f"어느 과제에도 없는 부분: {', '.join(sorted(unread, key=lambda s: int(s[1:])))}")
    return out, list(skipped.values()), notes


# ── 점검 워커 ─────────────────────────────────────────────────

def foreign_money(text: str, doc: str) -> list:
    """처리방침에 없는 금액. 모델이 과태료를 지어 쓰는 것을 막는다."""
    body = plain(doc)
    return [m.group(0) for m in MONEY.finditer(text) if plain(m.group(0)) not in body]


def settle(findings: list) -> list:
    """같은 항목에 문제와 '충족'이 함께 있으면 '충족'만 뺀다. 이것 때문에 맞는 지적까지 다시 쓰게 하지 않는다."""
    flawed = {f["code"] for f in findings if f["verdict"] in PROBLEMS | {"권고"}}
    return [f for f in findings if f["code"] not in flawed or f["verdict"] not in ("충족", "해당 없음")]


def finding_problems(f: dict, doc: str) -> list:
    body, bad, code = plain(doc), [], f["code"]
    if f.get("unsearched"):
        bad.append("문서의 일부만 읽고 없다고 했다. search_policy 로 문서 전체에서 찾아본 뒤 다시 판정한다")
    bad += [f"원문에 없는 인용: {q}" for q in f["quotes"] if len(plain(q)) < 5 or plain(q) not in body]
    bad += [f"자료에 없는 조문 ID: {b}" for b in f["basis"] if b not in LAWS]
    if f["verdict"] not in VERDICTS:
        return bad + [f"없는 판정: {f['verdict']}"]
    if f["verdict"] in ("충족", "미흡") and not f["quotes"]:
        bad.append(f"{f['verdict']}인데 인용이 없다")
    if f["verdict"] in ("누락", "미흡") and not f["basis"]:
        bad.append("근거 조문이 없다")
    advice = AI_ITEMS.get(code, {}).get("level") == "권고"
    if advice and f["verdict"] in ("누락", "미흡"):
        bad.append("권고 항목을 누락이나 미흡으로 판정했다. '권고'를 쓴다")
    if not advice and f["verdict"] == "권고":
        bad.append("의무 항목에 '권고'를 썼다")
    if code in ALWAYS and f["verdict"] == "해당 없음":
        bad.append("항상 필요한 항목에 '해당 없음'을 썼다")
    if f["verdict"] in PROBLEMS | {"권고"} and not f["fix"].strip():
        bad.append("보완 문구가 없다")
    bad += [f"처리방침에 없는 금액: {m}" for m in foreign_money(" ".join([f["title"], f["reason"], f["fix"]]), doc)]
    return bad


def check_draft(task: dict, findings: list, doc: str) -> list:
    """워커 한 명의 결과에서 고칠 점을 모은다. 비어 있으면 통과이다."""
    bad = [f"[{f['code']}] {p}" for f in findings for p in finding_problems(f, doc)]
    bad += [f"[{c}] 판정하지 않았다" for c in task["items"] if c not in {f["code"] for f in findings}]
    bad += [f"[{f['code']}] 맡지 않은 항목이다" for f in findings if f["code"] not in task["items"]]
    for c in task["items"]:
        kinds = {f["verdict"] for f in findings if f["code"] == c}
        if kinds & {"충족", "해당 없음"} and len(kinds) > 1:
            bad.append(f"[{c}] '충족'이나 '해당 없음'을 다른 판정과 함께 썼다")
    return bad


def clean_draft(task: dict, findings: list, doc: str) -> tuple:
    """다시 맡겨도 남은 문제를 결과에서 뺀다. (쓸 수 있는 결과, 점검하지 못한 항목)을 준다."""
    body, out = plain(doc), []
    for f in settle(findings):
        if f["code"] not in task["items"] or f["verdict"] not in VERDICTS:
            continue
        f = {**f, "quotes": [q for q in f["quotes"] if len(plain(q)) >= 5 and plain(q) in body],
             "basis": [b for b in f["basis"] if b in LAWS]}
        if finding_problems(f, doc):   # 근거를 잃은 판정은 단정하지 않는다
            if foreign_money(" ".join([f["title"], f["reason"], f["fix"]]), doc):
                continue
            f = {**f, "verdict": "확인 필요", "weak": True}
        out.append(f)
    return out, [c for c in task["items"] if c not in {f["code"] for f in out}]


# ── 유사 사례 워커 ────────────────────────────────────────────

def link_problems(link: dict, codes: list, web: list) -> list:
    rows = {r["id"]: r for r in web}
    bad, i, code = [], link["id"], link["code"]
    if code not in codes:
        bad.append(f"[{i}] 이번 점검에 없는 유형: {code}")
    if i in CASES:
        if code not in CASES[i]["issues"]:
            bad.append(f"[{i}] 위반 유형이 {code}가 아니다")
    elif i in rows:
        if rows[i]["code"] != code:
            bad.append(f"[{i}] {rows[i]['code']}로 찾은 결과를 {code}에 연결했다")
        proof = link["evidence"]
        if len(plain(proof)) < 10 or plain(proof) not in plain(rows[i]["content"]):
            bad.append(f"[{i}] 근거 문장이 검색 결과에 없다")
        elif not re.search(WEB_WORDS.get(code, "."), proof):
            bad.append(f"[{i}] 근거 문장이 {code}에 관한 것이 아니다")
    else:
        bad.append(f"[{i}] 없는 사례 ID이다")
    if MONEY.search(link["similar"] + link["different"]):
        bad.append(f"[{i}] 금액을 직접 썼다. 금액은 코드가 넣는다")
    return bad


def check_links(links: list, codes: list, web: list) -> list:
    return [p for l in links for p in link_problems(l, codes, web)]


def money_sentences(text: str) -> list:
    """웹 결과에서 금액이 든 문장을 그대로 꺼낸다."""
    return [s.strip() for s in re.split(r"(?<=[.!?다])\s+|\n", text) if MONEY.search(s)][:3]


def show_case(link: dict, web: list) -> dict:
    """사례의 사실과 금액은 모델의 글이 아니라 자료에서 가져온다."""
    more = {"similar": link["similar"], "different": link["different"], "code": link["code"]}
    if link["id"] in CASES:
        c = CASES[link["id"]]
        return {**more, "kind": "확인된 사례", **{k: c[k] for k in ("id", "date", "respondent", "violation", "facts", "sanctions", "order", "note", "url")}}
    r = next(r for r in web if r["id"] == link["id"])
    return {**more, "kind": "웹 검색 결과 · 공식 확인 전", "id": r["id"], "title": r["title"], "url": r["url"],
            "searched": r["searched"], "evidence": link["evidence"],
            # 금액이 이 유형의 위반에 대한 것인지는 알 수 없으므로 화면에 그렇게 밝힌다
            "amounts": money_sentences(r["content"])}


# ── 종합 ──────────────────────────────────────────────────────

def same_problem(a: list, b: list) -> bool:
    """두 묶음이 같은 문제인지 본다. 같은 유형이고, 첫 인용이 같거나 둘 다 통째로 없다는 지적이면 같다고 본다."""
    def keys(fs):
        out = set()
        for f in fs:
            kind = base_issue(f["code"]) or f["code"]
            out |= {(kind, plain(f["quotes"][0]))} if f["quotes"] else set()
            out |= {(kind, "누락")} if f["verdict"] == "누락" else set()
        return out
    return bool(keys(a) & keys(b))


def build_result(findings: list, groups: list, conflicts: list, links: list, web: list) -> list:
    """묶음마다 인용, 조문, 사례, 금액을 코드가 붙인다. findings 에는 F1, F2 같은 id 가 있다."""
    rows = {f["id"]: f for f in findings}
    open_ids = [i for i, f in rows.items() if f["verdict"] in PROBLEMS | {"권고"}]
    used, final = set(), []
    for g in groups:
        ids = [i for i in dict.fromkeys(g["ids"]) if i in open_ids and i not in used]
        if ids:
            used.update(ids)
            final.append({**g, "ids": ids})
    final += [{"ids": [i], "title": rows[i]["title"], "priority": "보통"} for i in open_ids if i not in used]
    order, joined = {"높음": 0, "보통": 1, "낮음": 2}, []
    for g in final:   # 다른 워커가 같은 문제를 냈으면 한 장으로 합친다. 이유와 보완은 모두 남긴다
        twin = next((j for j in joined if same_problem([rows[i] for i in j["ids"]], [rows[i] for i in g["ids"]])), None)
        if twin:
            twin["ids"] = twin["ids"] + g["ids"]
            twin["priority"] = min(twin["priority"], g["priority"], key=lambda p: order.get(p, 1))
        else:
            joined.append({**g})
    out = []
    for g in joined:
        fs = sorted((rows[i] for i in g["ids"]), key=lambda f: VERDICTS.index(f["verdict"]))
        out.append(card(g["title"], g["priority"], fs, fs[0]["verdict"],
                        "\n".join(dict.fromkeys(f["reason"] for f in fs)), "\n".join(dict.fromkeys(f["fix"] for f in fs if f["fix"])), links, web))
    for c in conflicts:   # 서로 다른 워커의 인용이 맞지 않을 때
        fs = [rows[i] for i in dict.fromkeys(c["ids"]) if i in rows and rows[i]["quotes"]]
        if len(fs) >= 2:
            out.append({**card(c["title"], "높음", fs, "미흡", c["reason"], c["fix"], links, web), "conflict": True})
    return sorted(out, key=lambda x: (order.get(x["priority"], 1), VERDICTS.index(x["verdict"])))


def card(title, priority, fs, verdict, reason, fix, links, web) -> dict:
    codes = list(dict.fromkeys(f["code"] for f in fs))
    issues = {base_issue(c) for c in codes} - {None}
    if verdict == "권고":   # 권고에는 제재 사례와 금액을 붙이지 않는다
        issues = set()
    cases = {l["id"]: show_case(l, web) for l in links if l["code"] in issues}
    return {"title": title, "priority": priority, "verdict": verdict, "codes": codes, "reason": reason, "fix": fix,
            "ids": [f["id"] for f in fs], "quotes": list(dict.fromkeys(q for f in fs for q in f["quotes"])),
            "basis": list(dict.fromkeys(b for f in fs for b in f["basis"])), "cases": list(cases.values()),
            "penalties": [p for p in PENALTIES if issues & set(p["issues"])]}


def final_check(result: dict, doc: str) -> list:
    """화면에 내보내기 직전에 한 번 더 본다."""
    body, bad = plain(doc), []
    for x in result["problems"]:
        bad += [f"원문에 없는 인용: {q}" for q in x["quotes"] if plain(q) not in body]
        bad += [f"없는 조문: {b}" for b in x["basis"] if b not in LAWS]
        bad += [f"처리방침에 없는 금액: {m}" for m in foreign_money(" ".join([x["title"], x["reason"], x["fix"]]), doc)]
    bad += [f"요약에 없는 금액: {m}" for m in foreign_money(result["summary"], doc)]
    return bad
