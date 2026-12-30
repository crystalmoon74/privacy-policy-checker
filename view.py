"""점검 결과를 화면에 보일 HTML 조각과 내려받을 보고서로 바꾼다. Streamlit 과 모델 없이 시험할 수 있다.

모델이 쓴 글, 처리방침, 웹 검색 결과는 모두 escape 를 거친다.
"""
import re
from collections import Counter
from html import escape

from checklist import AI_ITEMS
from checks import NAMES, split_sections
from consent import ITEMS as CONSENT
from tools import GUIDE, LAWS

VERDICT_HELP = {"누락": "필요한 내용이 없음", "미흡": "일부만 있거나 서로 다름", "확인 필요": "문서만으로는 알 수 없음",
                "권고": "법 의무는 아니지만 바람직함", "충족": "필요한 내용이 있음"}
MARK = {"누락": "●", "미흡": "◐", "확인 필요": "?", "권고": "＋", "충족": "✓"}
NOTICE = "법률 자문이 아닙니다. AI가 문서만 보고 점검한 결과이므로 최종 판단은 전문가에게 확인하세요."


def e(text) -> str:
    return escape(str(text), quote=True)


def lines(text: str) -> str:
    return "".join(f"<p>{e(t)}</p>" for t in text.split("\n") if t.strip())


def won(n: int) -> str:
    """1800000 → 180만 원"""
    parts, rest = [], n
    for size, unit in ((10 ** 8, "억"), (10 ** 4, "만")):
        if rest >= size:
            parts.append(f"{rest // size:,}{unit}")
            rest %= size
    if rest:
        parts.append(f"{rest:,}")
    return " ".join(parts or ["0"]) + " 원"


def link(url: str, text: str) -> str:
    """http(s) 주소만 링크로 만든다. 웹 검색 결과에 섞인 위험한 주소를 막는다."""
    return f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer">{e(text)}</a>' if re.match(r"https?://", url) else e(text)


PART = re.compile(r"(?<![A-Za-z0-9])S(\d{1,2})(?!\d)(?:(으로|로|은|는|이|가|을|를|과|와)(?![가-힣]))?")
JOSA = [("은", "는"), ("이", "가"), ("을", "를"), ("과", "와"), ("으로", "로")]   # (받침 있음, 받침 없음)


def named(text: str) -> str:
    """화면에서는 '처리방침'을 모두 '개인정보처리방침'으로 부른다. 인용문과 법 조문에는 쓰지 않는다."""
    return re.sub(r"(?:개인정보\s?)?처리\s?방침", "개인정보처리방침", text)


def readable(out: dict) -> dict:
    """모델의 글에 남은 S1 같은 내부 번호를 '제1조', '1번'처럼 문서에서 볼 수 있는 이름으로 바꾼다."""
    names = {}
    for s in split_sections(out["doc"]):
        m = re.match(r"\s*(제\s*\d+\s*조(?:의\s*\d+)?)|\s*(\d{1,2})\.", s["title"])
        names[s["id"]] = (m.group(1) or m.group(2) + "번") if m else "머리말" if s["id"] == "S0" else f"'{s['title'][:20]}'"

    def one(m):
        name, tail = names.get("S" + m.group(1)), m.group(2) or ""
        if not name:
            return m.group(0)
        last = re.sub(r"[^가-힣]", "", name)[-1:]
        closed = bool(last) and (ord(last) - 0xAC00) % 28 > 0
        return name + next((a if closed else b for a, b in JOSA if tail in (a, b)), tail)

    def walk(x, key=""):
        if isinstance(x, dict):
            web = "evidence" in x and "url" in x   # 웹에서 찾은 글의 제목은 바꾸지 않는다
            return {k: v if web and k == "title" else walk(v, k) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v, key) for v in x]
        if not isinstance(x, str):
            return x
        if key in ("title", "reason", "fix", "brief", "summary", "sections", "problems"):
            return named(PART.sub(one, x))
        return named(x) if key in ("similar", "different", "facts", "note", "when", "name") else x
    return {**out, **{k: walk(out[k], k) for k in ("result", "plan", "drafts", "log", "consent") if k in out}}


def is_ai(card: dict) -> bool:
    return any(c in AI_ITEMS for c in card["codes"])


def split_cards(problems: list) -> tuple:
    """(고칠 곳, 확인할 곳, AI 에이전트 점검)으로 나눈다. 한 장은 한 곳에만 나온다."""
    ai = [p for p in problems if is_ai(p)]
    rest = [p for p in problems if not is_ai(p)]
    return [p for p in rest if p["verdict"] != "확인 필요"], [p for p in rest if p["verdict"] == "확인 필요"], ai


def sanctions(case: dict) -> str:
    out = []
    for s in case["sanctions"]:
        scope = f" <small>({e(s['scope'])})</small>" if s.get("scope") else ""
        out.append(f"<li><b>{e(s['type'])}{' ' + won(s['amount']) if s['amount'] else ''}</b>{scope}</li>")
    return f"<ul>{''.join(out)}</ul>" if out else "<p>금액이나 처분이 확인되지 않음</p>"


def case_html(c: dict) -> str:
    if c["kind"] != "확인된 사례":
        money = "".join(f"<p>“{e(m)}”</p>" for m in c["amounts"])
        money = f"<p><small>글에서 금액이 나온 문장입니다. 이 위반에 대한 금액인지는 확인하지 못했습니다.</small></p>{money}" if money else ""
        return (f'<div class="case web"><span class="tag line">웹 검색 결과 · 공식 확인 전</span><h4>{link(c["url"], c["title"] or c["url"])}</h4>'
                f'<p>“{e(c["evidence"])}”</p>{money}<p><b>비슷한 점</b> {e(c["similar"])}</p><p><b>다른 점</b> {e(c["different"])}</p>'
                f'<p><small>{e(c["searched"])} 검색</small></p></div>')
    who = "회사 이름 비공개" if c["respondent"] == "비공개" else c["respondent"]
    return (f'<div class="case"><span class="tag">확인된 사례</span><h4>{e(who)} · {e(c["date"][:4])}년</h4><p>{e(c["facts"])}</p>{sanctions(c)}'
            + (f'<p><small>{e(c["note"])}</small></p>' if c["note"] else "")
            + f'<p><b>비슷한 점</b> {e(c["similar"])}</p><p><b>다른 점</b> {e(c["different"])}</p>'
            f'<p><small>{link(c["url"], "공식 결정문 " + c["id"])}</small></p></div>')


def penalty_html(p: dict) -> str:
    first = p.get("first_offence")
    more = f" 최근 결정문에서 확인한 1회 위반 기준금액은 {won(first['amount'])}입니다." if first else ""
    return f"<li><b>{e(p['type'])} {e(p['limit'])}</b> · {e(p['when'])}.{more} <small>{e(LAWS[p['law']]['label'])}</small></li>"


def fold(title: str, body: str, open_: bool = False) -> str:
    return f'<details{" open" if open_ else ""}><summary>{title}</summary><div class="in">{body}</div></details>'


def card_html(c: dict, n: int) -> str:
    kind = f'<span class="tag v" title="{e(VERDICT_HELP[c["verdict"]])}">{MARK[c["verdict"]]} {e(c["verdict"])}</span>'
    top = f'<span class="tag high">우선순위 높음</span>' if c["priority"] == "높음" else f'<span class="tag line">우선순위 {e(c["priority"])}</span>'
    quotes = "".join(f"<blockquote>{e(q)}</blockquote>" for q in c["quotes"])
    names = " · ".join(e(NAMES[x]["name"]) for x in c["codes"])
    out = [f'<article class="card"><div class="tags">{kind}{top}</div><h3>{n}. {e(c["title"])}</h3><p class="items">{names}</p>',
           quotes and f'<h4>개인정보처리방침의 문장</h4>{quotes}', f'<h4>왜 문제인가요</h4>{lines(c["reason"])}',
           f'<h4>이렇게 고쳐 보세요</h4><div class="fix">{lines(c["fix"])}</div>']
    if c["basis"]:
        body = "".join(f'<p><b>{link(LAWS[b]["url"], LAWS[b]["label"])}</b></p><p class="law">{e(LAWS[b]["text"])}</p>' for b in c["basis"])
        out.append(fold(f'근거 조문 {len(c["basis"])}개', body))
    guides = [g for x in c["codes"] if x in AI_ITEMS for g in AI_ITEMS[x]["guide"]]
    if guides:
        body = "".join(f'<li>{e(named(GUIDE[g]["summary"]))} <small>({e(GUIDE[g]["page"])}쪽)</small></li>' for g in dict.fromkeys(guides))
        out.append(fold("에이전틱 AI 안내서의 내용", f"<ul>{body}</ul>"))
    if c["cases"]:
        out.append(fold(f'비슷한 제재 사례 {len(c["cases"])}건', "".join(case_html(x) for x in c["cases"])))
    if c["penalties"]:
        note = ("<p><small>법에 정해진 상한입니다. 이 문서가 실제로 내야 할 금액이 아니며, 내용 일부가 빠졌다고 곧바로 부과된다는 뜻도 아닙니다. "
                "과징금은 위반으로 얻은 이익 등에 매기는 돈이고, 과태료는 의무를 지키지 않았을 때 내는 돈입니다. 둘 다 형사 처벌인 벌금과 다릅니다.</small></p>")
        out.append(fold("법에 정해진 금액", f'<ul>{"".join(penalty_html(p) for p in c["penalties"])}</ul>{note}'))
    return "".join(x for x in out if x) + "</article>"


def summary_html(result: dict) -> str:
    n = Counter(p["verdict"] for p in result["problems"])
    n["충족"] = len({f["code"] for f in result["passed"]})
    chips = "".join(f'<li><b>{n[v]}</b><span>{MARK[v]} {v}</span><small>{VERDICT_HELP[v]}</small></li>'
                    for v in ("누락", "미흡", "확인 필요", "권고", "충족") if v != "권고" or result["ai"])
    return f'<section class="sum"><h2>{len(result["problems"])}가지를 살펴보세요</h2><p>{e(result["summary"])}</p><ul class="count">{chips}</ul></section>'


def rest_html(result: dict) -> str:
    """충족, 해당 없음, 점검하지 못한 항목."""
    def names(rows):
        out = {}
        for r in rows:
            out.setdefault(r["code"], r["reason"])
        return "".join(f"<li><b>{e(NAMES[c]['name'])}</b> {e(r)}</li>" for c, r in out.items())
    out = ""
    if result["unchecked"]:
        body = "".join(f"<li>{e(NAMES[c]['name'])}</li>" for c in result["unchecked"])
        out += fold(f'점검하지 못한 항목 {len(result["unchecked"])}개', f"<p>충족했다는 뜻이 아닙니다. 다시 점검하거나 직접 확인해 주세요.</p><ul>{body}</ul>", True)
    if result["passed"]:
        out += fold(f'충족한 항목 {len({f["code"] for f in result["passed"]})}개', f'<ul>{names(result["passed"])}</ul>')
    if result["not_applied"]:
        out += fold(f'해당하지 않는 것으로 본 항목 {len({f["code"] for f in result["not_applied"]})}개',
                    f'<p>실제로 하고 있다면 개인정보처리방침에 더해야 합니다.</p><ul>{names(result["not_applied"])}</ul>')
    return out


def consent_tip(result: dict) -> str:
    """동의 창 문구를 넣지 않았을 때, 제3자 제공이 있는 문서에만 붙이는 참고 안내."""
    codes = {c for p in result["problems"] for c in p["codes"]} | {f["code"] for f in result["passed"]}
    if not codes & {"third_party", "ai_recipient"}:
        return ""
    body = "".join(f"<li>{n}</li>" for n, _ in CONSENT.values())
    return fold("참고: 제3자 제공 동의를 받는 창에서 따로 확인할 다섯 가지",
                f'<p>개인정보처리방침이 아니라 <b>동의를 받을 때</b> 알려야 하는 내용이라 점검하지 않았습니다. 위의 "동의 창 문구도 점검하기"에 문구를 넣으면 함께 점검합니다.</p><ol>{body}</ol>'
                f'<p><small>{link(LAWS["LAW-17-2"]["url"], LAWS["LAW-17-2"]["label"])}</small></p>')


def consent_html(c: dict) -> str:
    """동의 창 점검 결과. 다섯 항목을 차례로 보이고 처리방침과 다른 곳을 덧붙인다."""
    if c["error"]:
        return "<p>동의 창 문구를 점검하지 못했습니다. 잠시 뒤에 다시 점검해 주세요.</p>"
    if not c["third_party"]:
        return "<p>넣은 글에서 다른 회사에 개인정보를 제공하는 동의 문구를 찾지 못해 다섯 가지를 점검하지 않았습니다. 수집·이용 동의는 점검 범위가 아닙니다.</p>"
    quote = lambda q, who="": f"<blockquote>{f'<small>{who}</small><br>' if who else ''}{e(q)}</blockquote>"
    rows = ""
    for i in sorted(c["items"], key=lambda i: i["verdict"] == "충족"):
        rows += (f'<li><span class="tag v">{MARK[i["verdict"]]} {e(i["verdict"])}</span> <b>{CONSENT[i["code"]][0]}</b>{"".join(map(quote, i["quotes"]))}<p>{e(i["reason"])}</p>'
                 + (f'<div class="fix">{lines(i["fix"])}</div>' if i["verdict"] != "충족" else "") + "</li>")
    rows += "".join(f'<li><span class="tag line">점검하지 못함</span> <b>{CONSENT[x][0]}</b><p>직접 확인해 주세요.</p></li>' for x in c["unchecked"])
    for x in c["conflicts"]:
        rows += (f'<li><span class="tag v">↔ 개인정보처리방침과 다름</span> <b>{e(x["title"])}</b>{quote(x["consent_quote"], "동의 창")}{quote(x["policy_quote"], "개인정보처리방침")}'
                 f'<p>{e(x["reason"])}</p><div class="fix">{lines(x["fix"])}</div></li>')
    law = LAWS["LAW-17-2"]
    return (f'<article class="card"><ul class="five">{rows}</ul>'
            + fold("근거 조문", f'<p><b>{link(law["url"], law["label"])}</b></p><p class="law">{e(law["text"])}</p>') + "</article>")


def consent_count(c: dict) -> int:
    return 0 if c["error"] else sum(i["verdict"] != "충족" for i in c["items"]) + len(c["conflicts"])


# ── 팀이 일한 과정 ─────────────────────────────────────────────

class Progress:
    """graph.run_team 의 watch 로 받은 소식을 워커 카드로 바꾼다."""

    def __init__(self):
        self.steps, self.rows = "plan", {}

    def update(self, news: dict) -> None:
        for node, change in news.items():
            if node == "plan":
                self.steps = "work"
                self.rows = {("check", i): {"name": t["name"], "items": t["items"], "state": "점검 중"} for i, t in enumerate(change["plan"])}
                self.rows[("cases", 0)] = {"name": "비슷한 제재 사례 찾기", "items": [], "state": "찾는 중"}
            elif node in ("check_worker", "case_worker"):
                for d in change["drafts"]:
                    n = len(d.get("findings", d.get("links", [])))
                    self.rows[(d["kind"], d["idx"])].update(state="실패" if d["error"] else "완료", count=n)
            elif node == "review":
                for job in change["todo"]:
                    self.rows[(job["kind"], job["idx"])]["state"] = "다시 확인 중"
                self.steps = "work" if change["todo"] else "write"
            elif node == "synthesize":
                self.steps = "done"

    def html(self) -> str:
        order = ["plan", "work", "write", "done"]
        now = order.index(self.steps)
        names = ["과제 나누기", "워커들이 동시에 점검", "결과 합치기"]
        steps = "".join(f'<li class="{"on" if i == now else "ok" if i < now else ""}">{"✓ " if i < now else ""}{n}</li>' for i, n in enumerate(names))
        cards = "".join(
            f'<li class="{"ok" if r["state"] == "완료" else "run"}"><b>{e(r["name"])}</b><span>{e(r["state"])}{" · 결과 " + str(r["count"]) + "개" if r["state"] == "완료" else ""}</span>'
            f'<small>{e(", ".join(NAMES[c]["name"] for c in r["items"][:4]))}{" 외 " + str(len(r["items"]) - 4) + "개" if len(r["items"]) > 4 else ""}</small></li>'
            for r in self.rows.values())
        return f'<div class="prog" role="status"><ol class="steps">{steps}</ol><ul class="workers">{cards}</ul></div>'


def process_html(out: dict) -> str:
    """워커마다 받은 과제와 낸 결과, 실행 시간 막대, 다시 맡긴 이유."""
    s = out["stats"]
    calls = ", ".join(f"{name} {s['calls'].get(k, 0)}번" for k, name in
                      (("search_law", "법령"), ("search_policy", "문서 안 찾기"), ("search_cases", "사례"), ("search_web", "웹 검색 요청")))
    total = (f'<p>도구 사용: {calls}(실제 웹 검색 {s["tavily"]}번). 토큰: 입력 {s["tokens_in"]:,}, 출력 {s["tokens_out"]:,}. '
             f'상한에 막힌 호출 {s["blocked"]}번.</p>')
    if not out.get("plan"):
        return f'<p>에이전트 하나가 문서 전체를 읽고 점검, 사례 찾기, 정리를 모두 했습니다({s["seconds"]:.0f}초).</p>{total}'
    bars = [("과제 나누기", l) for l in out["log"] if l["node"] == "plan"]
    bars += [(d["name"] + (" (다시)" if d["round"] > 1 else ""), d) for d in sorted(out["drafts"], key=lambda d: (d["round"], d["kind"], d["idx"]))]
    bars += [("결과 합치기", l) for l in out["log"] if l["node"] == "synthesize"]
    t0 = min(b["start"] for _, b in bars)
    length = max(b["end"] for _, b in bars) - t0 or 1
    rows = "".join(
        f'<li><span>{e(name)}</span><i><b class="{"again" if b.get("round", 1) > 1 else ""}" style="margin-left:{(b["start"] - t0) / length * 100:.1f}%;'
        f'width:{max((b["end"] - b["start"]) / length * 100, .8):.1f}%"></b></i><small>{b["end"] - b["start"]:.0f}초</small></li>' for name, b in bars)
    why = {}
    for l in out["log"]:
        for c in l.get("checked", []):
            if c["problems"] and c["round"] == 1:
                why[(c["kind"], c["idx"])] = c["problems"]
    work = ""
    for i, t in enumerate(out["plan"]):
        ds = [d for d in out["drafts"] if d["kind"] == "check" and d["idx"] == i]
        found = "".join(f'<li>{MARK.get(f["verdict"], "－")} {e(f["verdict"])} · {e(f["title"])}</li>' for f in ds[0]["findings"]) or "<li>결과를 내지 못했습니다.</li>"
        again = f'<h4>코드 검사 뒤 다시 맡긴 이유</h4><ul>{"".join(f"<li>{e(p)}</li>" for p in why.get(("check", i), []))}</ul>' if len(ds) > 1 else ""
        work += fold(e(t["name"]), f'<h4>받은 과제</h4><p>{e(t["brief"])}</p><p><small>읽은 부분: {e(", ".join(t["sections"]))} · 항목: '
                     f'{e(", ".join(NAMES[c]["name"] for c in t["items"]))}</small></p><h4>처음 낸 결과</h4><ul>{found}</ul>{again}')
    ds = [d for d in out["drafts"] if d["kind"] == "cases"]
    found = "".join(f'<li>{e(l["id"])} → {e(NAMES[l["code"]]["name"])}</li>' for l in ds[0]["links"]) or "<li>맞는 사례를 찾지 못했습니다.</li>"
    again = f'<h4>코드 검사 뒤 다시 맡긴 이유</h4><ul>{"".join(f"<li>{e(p)}</li>" for p in why.get(("cases", 0), []))}</ul>' if len(ds) > 1 else ""
    work += fold("비슷한 제재 사례 찾기", f"<h4>받은 과제</h4><p>이번 점검의 유형마다 비슷한 제재 사례를 찾는다.</p><h4>처음 낸 결과</h4><ul>{found}</ul>{again}")
    return (f'<p>과제 {len(out["plan"])}개와 사례 찾기를 워커 {len(out["plan"]) + 1}명이 동시에 했습니다. 모두 {s["seconds"]:.0f}초 걸렸고, '
            f'다시 맡긴 일은 {s["retries"]}개입니다.</p><ul class="bars">{rows}</ul>{work}{total}')


# ── 내려받는 보고서 ───────────────────────────────────────────

def report(out: dict) -> str:
    r = out["result"]
    t = lambda s: re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", str(s))
    md = ["# 개인정보처리방침 점검 결과", "", f"> {NOTICE}", "", t(r["summary"]), ""]
    for n, c in enumerate(r["problems"], 1):
        md += [f"## {n}. {t(c['title'])}", "", f"- 판정: {c['verdict']} / 우선순위: {c['priority']}"]
        md += [f"- 개인정보처리방침의 문장: \"{t(q)}\"" for q in c["quotes"]]
        md += [f"- 이유: {t(c['reason']).replace(chr(10), ' ')}", f"- 보완: {t(c['fix']).replace(chr(10), ' ')}"]
        md += [f"- 근거: {LAWS[b]['label']}" for b in c["basis"]]
        for x in c["cases"]:
            if x["kind"] == "확인된 사례":
                money = ", ".join(f"{s['type']}{' ' + won(s['amount']) if s['amount'] else ''}{'(' + s['scope'] + ')' if s['scope'] else ''}" for s in x["sanctions"])
                md.append(f"- 비슷한 사례: {t(x['respondent'])} ({x['date']}), {money or '처분 확인되지 않음'}, {x['url']}")
            else:
                md.append(f"- 웹 검색 결과(공식 확인 전): {t(x['title'])}, {x['url']}")
        md.append("")
    c = out.get("consent")
    if c and not c["error"] and c["third_party"]:
        md += ["## 제3자 제공 동의 창", ""]
        md += [f"- {CONSENT[i['code']][0]}: {i['verdict']}. {t(i['reason'])} {t(i['fix'])}".rstrip() for i in c["items"]]
        md += [f"- {CONSENT[x][0]}: 점검하지 못함" for x in c["unchecked"]]
        md += [f"- 개인정보처리방침과 다름: {t(x['title'])}. 동의 창 \"{t(x['consent_quote'])}\" / 개인정보처리방침 \"{t(x['policy_quote'])}\". {t(x['fix'])}" for x in c["conflicts"]] + [""]
    if r["unchecked"]:
        md += ["## 점검하지 못한 항목", ""] + [f"- {NAMES[c]['name']}" for c in r["unchecked"]] + [""]
    return "\n".join(md)
