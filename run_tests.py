"""자동 테스트. 인터넷과 API 키 없이 실행된다.

    python run_tests.py
"""
import copy
import io
import json
import re
import sys
import time
import traceback
import zipfile

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from streamlit.testing.v1 import AppTest

import route
import view
from baseline import run_single
from build_law import articles, paragraphs
from check_cases import DATA, check_format, check_source, load
from check_guide import check_links, check_page
from check_inputs import check as check_input
from checklist import AI_ITEMS, ALWAYS, CONDITIONAL, ITEMS, ai_mentions, needs_ai_check
from checks import MAX_TASKS, build_result, check_draft, check_links as check_case_links, clean_draft, fix_plan, foreign_money, money_sentences, settle, split_sections
from compare import score
from graph import RULES, Brain, Draft, Finding, merged, only, run_team
from consent import ITEMS as CONSENT, check_consent
from load_policy import MAX_BYTES, PolicyError, fetch, from_file, from_link, from_text, is_public, safe_target
from route import TEAM_FROM, choose_mode, run_check
from tools import WebSearch, find_laws, policy_search, search_cases

CASES, PENALTIES = load("cases.json"), load("penalties.json")
LAWS = {r["id"]: r for r in load("law.json")}

PAGE = """안건번호 : 제2099-001-001호 신청인 : 가나다㈜ 의결연월일 : 2099. 1. 2.
【주문】 과 태 료 : 1,800,000원 【이유】 처리방침을 수립하지 않은 행위는 위반에 해당한다."""
CASE = {"id": "2099-001-001", "date": "2099-01-02", "respondent": "가나다㈜",
        "sanctions": [{"type": "과태료", "amount": 1800000, "scope": "이 위반만"}],
        "quote": "처리방침을 수립하지 않은 행위는 위반에 해당한다"}


def changed_case(**kw):
    cases = copy.deepcopy(CASES)
    cases[0].update(kw)
    return check_format(cases, PENALTIES, LAWS)


def test_laws_cover_checklist():
    """모든 점검 항목의 근거 조문이 자료에 있다."""
    assert not [b for item in ITEMS.values() for b in item["basis"] if b not in LAWS]
    assert len(ALWAYS) == 7 and len(CONDITIONAL) == 8


def test_consent_notice_is_not_basis():
    """동의를 받을 때 알릴 사항(법 제17조제2항)을 처리방침 항목의 근거로 쓰지 않는다."""
    assert not [c for c, item in {**ITEMS, **AI_ITEMS}.items() if "LAW-17-2" in item["basis"]]
    assert not [d["id"] for row in load("inputs.json") for d in row["defects"] if "LAW-17-2" in d["basis"]]


def test_law_text():
    """항목표의 핵심 문구가 실제 조문에 있다."""
    assert "3의2. 개인정보의 파기절차 및 파기방법" in LAWS["LAW-30-1"]["text"]
    assert "안전성 확보 조치" in LAWS["DEC-31-1"]["text"]
    assert not [i for i, r in LAWS.items() if not r["text"].strip() or r["text"].startswith("삭제")]


def test_law_parser():
    """항과 호를 나누고, 삭제된 항과 부칙은 빼는지."""
    text = "제2조(정의) ① 첫 항 <개정 2020. 1. 1.>\n1. 첫 호\n2. 삭제 <2021. 1. 1.>\n② 삭제 <2021. 1. 1.>\n③ 셋째 항\n제1조(시행일) 부칙"
    found = articles(text)
    assert list(found) == ["2"]
    assert paragraphs(found["2"][1]) == [(1, "첫 항\n1. 첫 호"), (3, "셋째 항")]


def test_data_is_valid():
    assert check_format(CASES, PENALTIES, LAWS) == []
    assert len(CASES) >= 15


def test_format_catches_errors():
    good = CASES[0]["sanctions"][0]
    assert changed_case(url="https://blog.example.com/1")
    assert changed_case(issues=["없는유형"])
    assert changed_case(quote="")
    assert changed_case(id=CASES[1]["id"])
    assert changed_case(sanctions=[{**good, "scope": ""}])
    assert changed_case(sanctions=[{**good, "amount": 0}])


def test_penalty_catches_errors():
    for kw in ({"law": "LAW-999-1"}, {"limit": "9천만원 이하"}, {"clause": "99."}):
        rows = copy.deepcopy(PENALTIES)
        rows[0].update(kw)
        assert check_format(CASES, rows, LAWS), kw


def test_source_check():
    assert check_source(CASE, PAGE) == []
    wrong = {"id": "2099-001-002", "date": "2099-01-03", "respondent": "다른회사",
             "quote": "과태료를 1억 원 부과한다",
             "sanctions": [{"type": "과태료", "amount": 18000000, "scope": "이 위반만"}]}
    for key, value in wrong.items():
        assert len(check_source({**CASE, key: value}, PAGE)) == 1, key


def test_ai_words():
    """AI를 쓰는 문서와, 비슷한 글자만 있는 문서를 구분한다."""
    for text in ("AI 상담 서비스를 제공합니다", "생성형 인공지능을 이용", "상담 에이전트가 답변", "챗봇 문의", "OpenAI의 LLM API"):
        assert ai_mentions(text), text
    for text in ("브라우저 에이전트(User-Agent) 정보", "EMAIL 주소를 수집", "여행사 에이전트에게 제공", "MAIN 서버", ""):
        assert not ai_mentions(text), text


def test_ai_check_follows_user():
    """처리방침에 AI 이야기가 없어도 사용자가 쓴다고 하면 점검한다."""
    assert needs_ai_check("주문 정보를 수집합니다", uses_ai=True)
    assert not needs_ai_check("주문 정보를 수집합니다")
    assert needs_ai_check("AI 상담을 제공합니다")
    assert not needs_ai_check("당사는 AI를 쓰지 않습니다", uses_ai=False)


def test_guide_links():
    guide = load("guide.json")
    assert check_links(guide, LAWS) == []
    assert not set(AI_ITEMS) & set(ITEMS)
    for code, kw in (("ai_vendor", {"guide": ["없음"]}), ("ai_vendor", {"basis": []}), ("ai_vendor", {"level": "권고"}),
                     ("ai_memory", {"level": "의무", "basis": ["LAW-30-1"]}), ("ai_vendor", {"base": "없음"})):
        items = {code: {**AI_ITEMS[code], **kw}}
        assert check_links(guide, LAWS, items), (code, kw)


def test_guide_page():
    page = "4-1 정보의 범위를 정하였는가? 권고 Ⅱ-4 ① 4-2 지체 없이 파기하는가? 의무 법 제21조"
    row = {"id": "x", "check": "4-1", "page": 60, "level": "권고", "evidence": "정보의 범위를"}
    assert check_page(row, page) == []
    assert check_page({**row, "level": "의무"}, page)
    assert check_page({**row, "evidence": "없는 구절"}, page)
    assert check_page({**row, "check": "4-9"}, page)


def read_input(row):
    return (DATA / row["file"]).read_text(encoding="utf-8")


def test_inputs_are_valid():
    rows = load("inputs.json")
    assert len(rows) == 5
    for row in rows:
        assert check_input(row, read_input(row), LAWS) == []


def test_inputs_catch_errors():
    """정답표를 일부러 틀리게 고치면 잡는다."""
    def put(key, value):
        return lambda r: r["defects"][0].update({key: value})
    wrong = {
        "문서에 없는 문장": put("quotes", ["문서에 없는 문장입니다"]),
        "빠졌다고 했는데": put("absent", ["회원 탈퇴"]),
        "없는 조문": put("basis", ["LAW-999-1"]),
        "판정이나 근거": put("verdict", "위반"),
        "정답이 없는": lambda r: r["ok"].remove("purpose"),
        "정답이 둘 이상": lambda r: r["ok"].append("destruction"),
        "점검 대상이 아닌": lambda r: r["ok"].append("ai_vendor"),
        "항상 확인할": lambda r: (r["ok"].remove("purpose"), r["na"].update(purpose="없음")),
        "과제가 없는": lambda r: r["tasks"][0]["items"].remove("purpose"),
        "과제가 겹치는": lambda r: r["tasks"][0]["items"].append("purpose"),
        "해당 없는 항목을": lambda r: r["tasks"][0]["items"].append("cookies"),
        "문제 번호가": lambda r: r["defects"][1].update(id=r["defects"][0]["id"]),
        "함정 문장이": lambda r: r["traps"][0].update(quote="문서에 없는 함정"),
    }
    good = load("inputs.json")[0]
    for message, change in wrong.items():
        row = copy.deepcopy(good)
        change(row)
        assert any(message in b for b in check_input(row, read_input(good), LAWS)), message


# ── 검색 도구 ─────────────────────────────────────────────────

def test_law_search():
    assert [r["id"] for r in find_laws("LAW-26-2 DEC-31-1")] == ["LAW-26-2", "DEC-31-1"]
    assert find_laws("파기 절차와 방법")[0]["id"].startswith("LAW-21")
    assert "DEC-44_4-1" in [r["id"] for r in find_laws("자동화된 결정 기준 공개")]
    assert find_laws("zzqq") == []


def test_case_search_hides_money():
    text = search_cases.invoke({"codes": ["outsourcing", "cookies", "없음"]})
    assert "outsourcing: 8건" in text and "cookies: 0건" in text and "없는 코드" in text
    assert "1,800,000" not in text and "sanctions" not in text


def test_web_limits():
    asked = []

    def nothing(query, domains):
        asked.append((query, domains))
        return []
    web = WebSearch(search=nothing, has_key=True)
    assert web.run("outsourcing").startswith("거절") and not asked      # 사례가 있는 유형은 찾지 않는다
    web.run("cookies")                                                  # 공식 사이트에 없으면 한 번 더 넓혀 찾는다
    assert [bool(d) for _, d in asked] == [True, False]
    web.run("security")
    assert len(asked) == 3 and web.run("sensitive").startswith("거절")
    again = WebSearch(used=web.used, search=nothing, has_key=True)      # 다시 맡겨도 횟수가 이어진다
    assert again.run("cookies").startswith("거절") and len(asked) == 3
    assert not any("모아담" in q for q, _ in asked)


def test_web_failures():
    def broken(query, domains):
        raise RuntimeError
    assert "실패" in WebSearch(search=broken, has_key=True).run("cookies")
    web = WebSearch(has_key=False)
    assert "키가 없어" in web.run("cookies") and web.used == 0 and web.note


# ── 코드 검사 ─────────────────────────────────────────────────

DOC = "우리 회사 처리방침\n1. 목적\n회원 관리를 위해 이름을 처리합니다.\n2. 기간\n회원 탈퇴 때까지 보유합니다. 배송비 3,000원\n3. 파기\n지체 없이 파기합니다."
TASK = {"name": "과제", "items": ["purpose"], "sections": ["S1"], "brief": ""}


def found(**kw):
    return {"code": "purpose", "verdict": "충족", "title": "제목", "quotes": ["회원 관리를 위해 이름을 처리합니다."],
            "basis": ["LAW-30-1"], "reason": "이유", "fix": "", **kw}


def test_sections():
    assert [s["title"] for s in split_sections(DOC)] == ["우리 회사 처리방침", "1. 목적", "2. 기간", "3. 파기"]
    for row in load("inputs.json"):
        text = read_input(row)
        parts = split_sections(text)
        assert "".join("".join(p["text"].split()) for p in parts) == "".join(text.split())   # 빠지는 글이 없다
    assert len(split_sections("제목 없는 글입니다.\n" * 1000)) > 3


def test_plan_repair():
    parts = split_sections(DOC)
    task = {"name": "가", "items": ["purpose", "없는코드", "purpose"], "sections": ["S1", "S99"], "brief": ""}
    tasks, na, notes = fix_plan([task], [{"code": "cookies", "stated": False, "reason": ""}, {"code": "rights", "stated": False, "reason": ""}], parts, False)
    assert tasks[0]["items"] == ["purpose"] and tasks[0]["sections"] == ["S1"]
    assert {c for t in tasks for c in t["items"]} == set(ITEMS) - {"cookies"} and [n["code"] for n in na] == ["cookies"]
    many = [{"name": c, "items": [c], "sections": ["S1"], "brief": ""} for c in ITEMS]
    tasks, _, _ = fix_plan(many, [], parts, True)
    assert len(tasks) == MAX_TASKS and {c for t in tasks for c in t["items"]} == set(ITEMS) | set(AI_ITEMS)


def test_draft_catches_errors():
    assert check_draft(TASK, [found()], DOC) == []
    assert check_draft(TASK, [found(quotes=["회원  관리를 위해\n이름을 처리합니다."])], DOC) == []   # 띄어쓰기 차이는 봐준다
    advice = {**TASK, "items": ["ai_memory"]}
    wrong = {
        "원문에 없는 인용": (TASK, [found(quotes=["회원 관리와 광고를 위해 처리합니다."])]),
        "자료에 없는 조문": (TASK, [found(basis=["LAW-999-1"])]),
        "판정하지 않았다": (TASK, []),
        "맡지 않은 항목": (TASK, [found(), found(code="fields")]),
        "인용이 없다": (TASK, [found(quotes=[])]),
        "근거 조문이 없다": (TASK, [found(verdict="누락", basis=[], fix="고친다")]),
        "보완 문구가 없다": (TASK, [found(verdict="누락")]),
        "처리방침에 없는 금액": (TASK, [found(reason="과태료 200만 원을 낼 수 있다")]),
        "의무 항목에 '권고'": (TASK, [found(verdict="권고", fix="고친다")]),
        "항상 필요한 항목": (TASK, [found(verdict="해당 없음")]),
        "권고 항목을": (advice, [found(code="ai_memory", verdict="누락", fix="고친다")]),
        "함께 썼다": (TASK, [found(), found(verdict="미흡", fix="고친다")]),
    }
    for message, (task, rows) in wrong.items():
        assert any(message in b for b in check_draft(task, rows, DOC)), message


def test_clean_draft():
    """다시 맡겨도 틀린 인용은 빼고, 근거를 잃은 판정은 '확인 필요'로 낮춘다."""
    good, lost = clean_draft(TASK, [found(quotes=["없는 문장입니다"])], DOC)
    assert good[0]["verdict"] == "확인 필요" and good[0]["quotes"] == [] and not lost
    assert clean_draft(TASK, [], DOC) == ([], ["purpose"])


def test_money():
    assert foreign_money("배송비 3,000원", DOC) == [] and foreign_money("과징금 2억 1,000만 원", DOC)
    text = "위원회는 과태료 360만 원을 부과했다. 다음 회의는 5월이다."
    assert money_sentences(text) == ["위원회는 과태료 360만 원을 부과했다."]


def test_case_links():
    case = next(c["id"] for c in CASES if c["issues"] == ["outsourcing"])
    web = [{"id": "WEB-1", "code": "cookies", "content": "쿠키 거부 방법을 알리지 않아 시정명령을 받았다. 유출로 과태료를 받았다."}]
    ok = {"id": case, "code": "outsourcing", "similar": "비슷", "different": "다름", "evidence": ""}
    page = {**ok, "id": "WEB-1", "code": "cookies", "evidence": "쿠키 거부 방법을 알리지 않아 시정명령을 받았다."}
    codes = ["outsourcing", "cookies", "overseas"]
    assert check_case_links([ok, page], codes, web) == []
    for proof in ("", "쿠키 때문에 과징금을 받았다는 글", "유출로 과태료를 받았다."):   # 없는 문장, 다른 위반의 문장
        assert check_case_links([{**page, "evidence": proof}], codes, web), proof
    for kw in ({"id": "2099-1"}, {"id": "WEB-9"}, {"code": "overseas"}, {"id": "WEB-1"}, {"code": "purpose"}, {"similar": "과태료 100만 원"}):
        assert check_case_links([{**ok, **kw}], codes, web), kw


def test_result_uses_data():
    """금액은 자료에서 오고, 권고에는 사례와 금액이 붙지 않으며, 묶이지 않은 결과도 남는다."""
    case = next(c for c in CASES if c["issues"] == ["outsourcing"])
    rows = [found(id="F1", code="ai_vendor", verdict="누락", fix="고친다"), found(id="F2", code="ai_memory", verdict="권고", fix="고친다"),
            found(id="F3", code="purpose", verdict="미흡", fix="고친다"), found(id="F4", code="fields")]
    links = [{"id": case["id"], "code": "outsourcing", "similar": "", "different": "", "evidence": ""}]
    out = build_result(rows, [{"ids": ["F1", "F99", "F4"], "title": "묶음", "priority": "높음"}], [], links, [])
    assert [x["ids"] for x in out] == [["F1"], ["F3"], ["F2"]]
    assert out[0]["cases"][0]["sanctions"] == case["sanctions"] and out[0]["penalties"]
    assert out[2]["cases"] == [] and out[2]["penalties"] == []


# ── 에이전트 팀. 가짜 모델로 흐름만 시험한다 ─────────────────────

class FakeBrain:
    def __init__(self, bad=None, wait=0.0):
        self.bad, self.wait, self.seen = bad, wait, []

    def plan(self, sections, ai):
        names = [["purpose", "fields"], ["retention", "destruction"], ["rights", "contact", "security"]]
        return {"tasks": [{"name": f"과제{i}", "items": c, "sections": ["S1"], "brief": ""} for i, c in enumerate(names)],
                "not_applied": [{"code": c, "stated": False, "reason": ""} for c in CONDITIONAL]}

    def check(self, text, limit, find, codes, sections):
        self.seen.append((text, limit))
        time.sleep(self.wait)
        self.items = codes
        first = "[다시 맡기는 이유]" not in text
        if "purpose" in codes and (self.bad == "error" or (self.bad == "once" and first)):
            raise RuntimeError
        quote = "없는 문장입니다" if "purpose" in codes and (self.bad == "quote" or (self.bad == "quote once" and first)) else "회원 관리를 위해 이름을 처리합니다."
        return {"findings": [found(code=c, quotes=[quote]) for c in codes] + ([found(code="지어낸코드")] if self.bad == "extra" else []), "missing": ""}, [], 0

    def cases(self, text, limit, web, codes):
        time.sleep(self.wait)
        return {"links": [], "missing": ""}, [], 0

    def summarize(self, text):
        return {"groups": [], "conflicts": [], "summary": "과태료 500만 원입니다"}


def test_team_runs_together():
    out = run_team(DOC, False, FakeBrain(wait=0.4))
    spans = [(d["start"], d["end"]) for d in out["drafts"]]
    assert len(spans) == 4 and max(s for s, _ in spans) < min(e for _, e in spans)   # 모두 겹치는 순간이 있다
    assert out["stats"]["retries"] == 0 and len(out["result"]["passed"]) == 7


def test_team_retries_once():
    for bad, retries in (("quote once", 1), ("once", 1), ("quote", 1), ("error", 1)):
        brain = FakeBrain(bad)
        out = run_team(DOC, False, brain)
        assert out["stats"]["retries"] == retries and len(brain.seen) == 4, bad          # 문제가 있던 워커만 한 번 더
        assert [n for _, n in brain.seen] == [4, 4, 4, 2]
        r = out["result"]
        assert brain.items == (["purpose", "fields"])
        if "once" in bad:
            assert len(r["passed"]) == 7 and not r["unchecked"]
        elif bad == "error":                                                             # 실패한 항목을 충족으로 처리하지 않는다
            assert r["unchecked"] == ["purpose", "fields"] and len(r["passed"]) == 5
        else:
            assert {x["verdict"] for x in r["problems"]} == {"확인 필요"} and len(r["passed"]) == 5
            assert "500만" not in r["summary"]                                            # 지어낸 금액은 요약에서 막는다


def test_retry_keeps_good_results():
    """다시 맡긴 워커가 고친 항목만 내도, 처음에 통과한 항목은 남는다. 첫 실제 실행에서 사라진 적이 있다."""
    class Half(FakeBrain):
        def check(self, text, limit, find, codes, sections):
            self.seen.append(codes)
            return {"findings": [found(code=c, quotes=["없는 문장입니다" if c == "fields" and limit == 4 else "회원 관리를 위해 이름을 처리합니다."])
                                 for c in codes], "missing": ""}, [], 0
    brain = Half()
    out = run_team(DOC, False, brain)
    assert brain.seen[-1] == ["fields"] and len(brain.seen) == 4          # 문제가 있던 항목만 다시 맡긴다
    assert len(out["result"]["passed"]) == 7 and not out["result"]["unchecked"]


def test_retry_keeps_good_findings_of_same_item():
    """같은 항목의 지적 두 개 중 하나만 고치게 했을 때 맞는 지적이 남는다. 비교 1차에서 배송업체 지적(B1)이 사라졌다."""
    q = "회원 관리를 위해 이름을 처리합니다."
    good = found(code="purpose", verdict="미흡", title="맞는 지적", quotes=[q], fix="고친다")
    first = [good, found(code="purpose", verdict="미흡", title="틀린 인용", quotes=["없는 문장입니다"], fix="고친다"), found(code="purpose", quotes=[q])]
    base = {"kind": "check", "idx": 0, "error": ""}
    again = {**base, "round": 2, "findings": [found(code="purpose", verdict="미흡", title="고친 지적", quotes=["지체 없이 파기합니다."], fix="고친다"), good]}
    rows = merged([{**base, "round": 1, "findings": first}, again], "check", DOC)[0]["findings"]
    assert [f["title"] for f in rows if f["verdict"] == "미흡"] == ["맞는 지적", "고친 지적"]
    assert [f["verdict"] for f in settle(rows)] == ["미흡", "미흡"]          # 문제와 함께 있는 충족은 뺀다


def test_absence_needs_whole_search():
    """문서 일부만 읽은 워커가 전체를 찾아보지 않고 '누락'이라고 하면 한 번 다시 맡긴다."""
    long = "\n".join(f"{i}. 제목{i}\n회원 관리를 위해 이름을 처리합니다." for i in range(1, 5))

    class Hasty(FakeBrain):
        used = []

        def check(self, text, limit, find, codes, sections):
            self.seen.append(codes)
            verdict = "누락" if "contact" in codes and limit == 4 else "충족"
            return {"findings": [found(code=c, verdict=verdict if c == "contact" else "충족", fix="고친다", quotes=["회원 관리를 위해 이름을 처리합니다."])
                                 for c in codes], "missing": ""}, self.used, 0
    brain = Hasty()
    out = run_team(long, False, brain)
    assert brain.seen[-1] == ["contact"] and not out["result"]["problems"] and len(out["result"]["passed"]) == 7
    brain = Hasty()
    brain.used = [{"tool": "search_policy", "args": {}}]                    # 찾아봤으면 그대로 받는다
    assert len(run_team(long, False, brain)["result"]["problems"]) == 1 and len(brain.seen) == 3


def test_policy_search():
    find = policy_search([{"id": "S1", "text": "가. 파기\n5일 안에 지웁니다"}, {"id": "S2", "text": "쿠키를 지웁니다"}])
    assert find.invoke({"query": "쿠키 지웁니다"}).startswith("[S2] 쿠키를 지웁니다\n[S1] 5일")
    assert "없다" in find.invoke({"query": "국외"})


def test_same_problem_is_one_card():
    """다른 워커가 같은 문장의 같은 문제를 내면 한 장이 되고, 이유와 보완은 모두 남는다."""
    rows = [found(id="F1", code="ai_vendor", verdict="미흡", quotes=["가나다라마"], reason="이름이 없다", fix="이름"),
            found(id="F2", code="outsourcing", verdict="누락", quotes=["가나다라마", "바"], reason="업무가 없다", fix="업무"),
            found(id="F3", code="outsourcing", verdict="미흡", quotes=["다른 문장입니다"], reason="다르다", fix="다름")]
    out = build_result(rows, [], [], [], [])
    assert [x["ids"] for x in out] == [["F1", "F2"], ["F3"]] or [x["ids"] for x in out] == [["F2", "F1"], ["F3"]]
    assert out[0]["verdict"] == "누락" and "이름이 없다" in out[0]["reason"] and "업무가 없다" in out[0]["reason"]


def test_extra_codes():
    out = run_team(DOC, False, FakeBrain("extra"))                          # 덧붙인 항목은 버리고 다시 맡기지 않는다
    assert out["stats"]["retries"] == 0 and len(out["result"]["passed"]) == 7
    form = only(Draft, "findings", Finding, ["purpose"])
    form(findings=[found()], missing="")
    try:
        form(findings=[found(code="PURPOSE-S1")], missing="")
    except ValueError:
        return
    raise AssertionError("지어낸 코드를 받았다")


class Stubborn(BaseChatModel):
    """상한을 무시하고 검색만 하려다, 막히면 답을 내는 가짜 모델."""
    @property
    def _llm_type(self):
        return "stubborn"

    def bind_tools(self, tools, **kw):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        n = len(messages)
        stop_now = any("limit" in str(m.content).lower() for m in messages if m.type == "tool")
        call = {"name": "Draft", "args": {"findings": [], "missing": ""}} if stop_now else {"name": "search_law", "args": {"query": "LAW-30-1"}}
        return ChatResult(generations=[ChatGeneration(message=AIMessage("", tool_calls=[{**call, "id": f"c{n}"}]))])


def test_tool_limit_is_code():
    for limit in (4, 2):
        _, calls, blocked = Brain(Stubborn()).check("점검", limit, 2, ["purpose"], [])
        assert len(calls) == limit and blocked == 1


# ── 비교 ──────────────────────────────────────────────────────

def test_single_uses_same_rules():
    """단일 에이전트도 같은 판정 기준, 같은 도구, 팀이 쓴 횟수의 상한을 받는다."""
    seen = {}

    class One:
        def agent(self, prompt, tools, limits, form, text, steps):
            seen.update(prompt=prompt, tools=[t.name for t in tools], limits=limits)
            rows = [found(code=c, priority="보통", quotes=["없는 문장입니다" if c == "fields" else "회원 관리를 위해 이름을 처리합니다."]) for c in ALWAYS]
            form(findings=rows, links=[], missing="", summary="")
            return {"findings": rows, "links": [], "missing": "", "summary": "과태료 500만 원"}, [], 0
    budget = {"search_law": 7, "search_cases": 5, "search_web": 0}
    out = run_single(DOC, False, budget, One(), WebSearch(has_key=False))
    assert RULES in seen["prompt"] and "최대 7번" in seen["prompt"] and "500만" not in out["result"]["summary"]
    assert seen["tools"] == ["search_law", "search_cases"] and seen["limits"] == {"search_law": 7, "search_cases": 5}
    assert len(out["result"]["passed"]) == 6 and out["result"]["problems"][0]["verdict"] == "확인 필요"   # 거르는 코드도 같다


def test_route():
    """길이의 경계와, 사용자가 직접 고른 방식이 우선하는지 본다."""
    assert choose_mode("가" * (TEAM_FROM - 1)) == "single" and choose_mode("가" * TEAM_FROM) == "team"
    assert choose_mode("가" + " " * TEAM_FROM) == "single"                  # 빈칸으로 길어진 것은 세지 않는다
    out = run_check(DOC, False, "team", brain=FakeBrain())
    assert out["mode"] == "team" and not out["auto"] and out["plan"]
    try:
        run_check(DOC, False, "둘 다")
    except ValueError:
        return
    raise AssertionError("없는 방식을 받았다")


def test_score():
    row = next(r for r in load("inputs.json") if r["id"] == "platform")
    doc = read_input(row)

    def card(code, verdict, quote, title):
        return {"codes": [code], "verdict": verdict, "title": title, "reason": "", "fix": "", "quotes": [quote]}
    cards = [card("retention", "미흡", "회사의 내부 방침에 따라 필요한 기간 동안", "부정 이용 기록의 기간이 불분명"),       # C1
             card("third_party", "미흡", "제공받는 자: 회사와 제휴한 업체", "동의 거부권이 없음"),                      # 같은 문장이지만 다른 문제
             card("cookies", "확인 필요", "쿠키, 광고 식별자, 접속 기록, 기기 정보를 자동으로 수집합니다", "거부 방법 확인"),  # 단정하지 않음
             card("overseas", "누락", "이전받는 자: Nuvistor Japan K.K.", "이전을 거부하는 방법이 없음"),               # C4. 판정이 다르다
             card("pseudonym", "확인 필요", "가명처리해 이용합니다", "가명정보 확인")]
    run = {"result": {"problems": cards}, "raw_findings": [{"quotes": ["없는 문장입니다", "통계 작성 후 1년"]}], "raw_links": [], "codes": [], "web_rows": []}
    s = score(row, run, doc)
    assert s["found"] == ["C1", "C4"] and s["same_verdict"] == 1
    assert len(s["wrong"]) == 1 and len(s["ask"]) == 1 and (s["quotes_ok"], s["quotes"]) == (1, 2)


# ── 불러오기 ──────────────────────────────────────────────────

def refused(run) -> str:
    try:
        run()
    except PolicyError as err:
        return str(err)
    raise AssertionError("막지 않았다")


BODY = "개인정보 처리방침\n" + "회원 관리를 위해 이름을 처리합니다.\n" * 20


def test_text_limits():
    assert from_text("\ufeff" + BODY.replace("\n", "\r\n") + "\u200b") == BODY.strip()
    assert "너무 짧" in refused(lambda: from_text("개인정보")) and "까지" in refused(lambda: from_text("개인정보" * 20000))
    assert from_text(BODY + "\n26. 12. 30. 오후 3:01 제목\nhttps://a.example/p 1/3") == BODY.strip()   # PDF 인쇄 머리말
    assert "없습니다" in refused(lambda: from_text("약관 " * 200)) and "넣어" in refused(lambda: from_text("  "))


def test_files():
    page = f"<html><head><title>제목</title></head><body><nav>메뉴</nav><script>나쁜글</script><p>{BODY.replace(chr(10), '<br>')}</p><ul><li>쿠키</li></ul></body></html>"
    text = from_file("a.html", page.encode())
    assert "- 쿠키" in text and "메뉴" not in text and "나쁜글" not in text and "제목" not in text
    assert from_file("a.txt", BODY.encode("cp949")) == BODY.strip()                      # 옛 한글 인코딩
    buf = io.BytesIO()
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body>' + "".join(f"<w:p><w:r><w:t>{l}</w:t></w:r></w:p>" for l in BODY.split("\n")) + "</w:body></w:document>")
    assert from_file("a.docx", buf.getvalue()) == BODY.strip()
    assert "PDF로 저장" in refused(lambda: from_file("a.hwp", b"")) and "5MB" in refused(lambda: from_file("a.txt", b"0" * (MAX_BYTES + 1)))
    assert "PDF" in refused(lambda: from_file("a.pdf", b"%PDF-broken")) and "워드" in refused(lambda: from_file("a.docx", b"PK"))
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (MAX_BYTES * 4 + 10))
    assert "워드" in refused(lambda: from_file("a.docx", bomb.getvalue()))


def test_private_links():
    """서버 자신이나 내부망으로 가는 링크를 막는다. 이름이 내부 주소를 가리켜도 막는다."""
    for ip in ("127.0.0.1", "10.1.1.1", "192.168.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fd00::1", "fe80::1%eth0",
               "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::"):
        assert not is_public(ip), ip
        refused(lambda: safe_target("https://a.example/", lambda *a, **k: [(0, 0, 0, "", ("8.8.8.8", 0)), (0, 0, 0, "", (ip, 0))]))
    assert is_public("8.8.8.8") and safe_target("https://a.example/x", lambda *a, **k: [(0, 0, 0, "", ("8.8.8.8", 0))])[1] == ["8.8.8.8"]
    for url in ("file:///etc/passwd", "ftp://a.example", "https://u:p@a.example", "https://a.example:22", "https://[bad", "javascript:alert(1)"):
        refused(lambda: safe_target(url, lambda *a, **k: [(0, 0, 0, "", ("8.8.8.8", 0))]))


def test_link_moves():
    seen = []

    def get(url, end):
        seen.append(url)
        if url.endswith("/old"):
            return 302, {"location": "/new"}, b""
        return 200, {"content-type": "text/html; charset=utf-8"}, f"<p>{BODY}</p>".encode()
    assert "이름을 처리" in from_link("a.example/old", get) and seen == ["https://a.example/old", "https://a.example/new"]
    assert "너무 많이" in refused(lambda: from_link("https://a.example/", lambda u, e: (302, {"location": u}, b"")))
    assert "열 수 없습니다" in refused(lambda: from_link("https://8.8.8.8/", lambda u, e: fetch("http://127.0.0.1/", e)))   # 이동한 뒤에도 다시 검사한다
    assert "404" in refused(lambda: from_link("https://a.example/", lambda u, e: (404, {}, b"")))
    assert "찾지 못했" in refused(lambda: from_link("https://a.example/", lambda u, e: (200, {"content-type": "text/html"}, b"<div id=root></div>")))
    assert "아닌 링크" in refused(lambda: from_link("https://a.example/", lambda u, e: (200, {"content-type": "image/png"}, b"x")))


# ── 화면 ──────────────────────────────────────────────────────

BAD = "<img src=x onerror=alert(1)>"


def test_view_is_escaped():
    """처리방침, 모델의 글, 웹 결과에 든 HTML은 글자로만 보인다."""
    web = {"kind": "웹 검색 결과 · 공식 확인 전", "id": "WEB-1", "title": BAD, "url": "javascript:alert(1)", "searched": "", "evidence": BAD, "amounts": [BAD], "similar": BAD, "different": BAD, "code": "cookies"}
    card = {"title": BAD, "priority": "높음", "verdict": "미흡", "codes": ["cookies"], "reason": BAD, "fix": BAD, "quotes": [BAD], "basis": ["LAW-30-1"], "cases": [web], "penalties": [], "ids": ["F1"]}
    result = {"summary": BAD, "problems": [card], "passed": [found(reason=BAD)], "not_applied": [], "unchecked": [], "ai": False}
    p = view.Progress()
    p.update({"plan": {"plan": [{"name": BAD, "items": ["purpose"]}]}})
    page = view.card_html(card, 1) + view.summary_html(result) + view.rest_html(result) + p.html()
    assert "<img" not in page and "href=\"javascript" not in page and "&lt;img" in page
    assert "<img" not in view.report({"result": result}).replace("\\<img", "")


def test_view_numbers():
    assert [view.won(n) for n in (1800000, 4483000000, 500, 100000000)] == ["180만 원", "44억 8,300만 원", "500 원", "1억 원"]
    for f in sorted((DATA.parent / "output" / "compare2").glob("*-2.json")):              # 저장된 실제 결과가 모두 그려지고 카드가 사라지지 않는다
        out = json.loads(f.read_text(encoding="utf-8"))
        assert sum(map(len, view.split_cards(out["result"]["problems"]))) == len(out["result"]["problems"])
        assert all(view.card_html(c, 1) for c in out["result"]["problems"]) and view.process_html(out) and view.report(out)


def test_readable():
    """내부 번호를 문서의 번호로 바꾸고 조사를 맞춘다. 인용과 조문 ID는 바꾸지 않는다."""
    out = {"doc": DOC, "result": {"problems": [{"reason": "S1은 S2와 다르고 S3는 S9이다. AWS1", "quotes": ["S1"]}]}}
    p = view.readable(out)["result"]["problems"][0]
    assert p == {"reason": "1번은 2번과 다르고 3번은 S9이다. AWS1", "quotes": ["S1"]}
    law = {"doc": "\n".join(f"제{i}조 (가)\n내용" for i in range(1, 5)), "result": {"summary": "S0은 S1을 본다"}}
    assert view.readable(law)["result"]["summary"] == "제1조는 제2조를 본다"


def test_name():
    """화면의 이름은 '개인정보처리방침'으로 통일하고, 인용문은 원문 그대로 둔다."""
    saved = json.loads((DATA.parent / "output" / "compare2" / "team-mall-2.json").read_text(encoding="utf-8"))
    out = view.readable({**saved, "consent": json.loads((DATA.parent / "output" / "consent" / "mall.json").read_text(encoding="utf-8"))})
    for old, new in zip(saved["result"]["problems"], out["result"]["problems"]):
        assert old["quotes"] == new["quotes"] and old["basis"] == new["basis"]
        assert not re.search("(?<!개인정보)처리방침", new["title"] + new["reason"] + new["fix"])
    assert view.named("처리방침과 개인정보 처리방침") == "개인정보처리방침과 개인정보처리방침"
    screen = re.sub("<blockquote>.*?</blockquote>", "", view.consent_html(out["consent"])).split("근거 조문")[0]
    assert "개인정보처리방침과 다름" in screen and not re.search("(?<!개인정보)처리방침", screen)


def test_progress():
    """워커가 끝날 때마다 화면의 상태가 바뀐다."""
    p, seen = view.Progress(), []

    def watch(news):
        p.update(news)
        seen.append([r["state"] for r in p.rows.values()])
    run_team(DOC, False, FakeBrain("quote once"), watch=watch)
    assert seen[0] == ["점검 중"] * 3 + ["찾는 중"] and any("완료" in s and "점검 중" in s for s in seen)
    assert ["다시 확인 중", "완료", "완료", "완료"] in seen and seen[-1] == ["완료"] * 4 and p.steps == "done"


# ── 동의 창 ───────────────────────────────────────────────────

ASK = "제공받는 자: 판매자 가나상사\n제공 목적: 배송\n제공 항목: 이름, 주소\n보유 기간: 1년\n동의를 거부할 수 있으며 거부하면 배송을 받을 수 없습니다."


def ask_form(**change):
    lines = dict(zip(CONSENT, ASK.split("\n")))
    items = [{"code": c, "verdict": "충족", "quotes": [q], "reason": "있다", "fix": ""} | change.get(c, {}) for c, q in lines.items()]
    return {"provide_quote": change.get("provide", "제공받는 자: 판매자 가나상사"), "third_party": True, "items": items, "conflicts": change.get("conflicts", [])}


def test_consent_retry():
    """없는 문장을 인용하면 이유를 붙여 한 번만 다시 맡긴다. 그래도 틀리면 충족이 아니라 점검하지 못함으로 둔다."""
    seen, bad = [], ask_form(period={"quotes": ["보유 기간: 5년"]})

    def ask(answers):
        def run(messages):
            seen.append(messages)
            return answers[min(len(seen), len(answers)) - 1]
        return run
    r = check_consent(ASK, DOC, ask([bad, ask_form()]))
    assert r["tries"] == 2 and "보유 기간: 5년" in seen[1][2]["content"] and len(r["items"]) == 5 and not r["unchecked"]
    seen.clear()
    r = check_consent(ASK, DOC, ask([ask_form(refuse={"verdict": "미흡", "quotes": [], "fix": "거부할 수 있다고 적는다"})]))
    assert r["tries"] == 2 and not r["unchecked"] and r["items"][-1]["verdict"] == "누락"   # 옮길 문장이 없는 미흡은 누락
    seen.clear()
    r = check_consent(ASK, DOC, ask([bad]))
    assert len(seen) == 2 and r["unchecked"] == ["period"] and len(r["items"]) == 4
    seen.clear()
    fake = {"title": "기간", "consent_quote": "보유 기간: 1년", "policy_quote": "지어낸 문장입니다", "reason": "", "fix": ""}
    assert check_consent(ASK, DOC, ask([ask_form(conflicts=[fake])]))["conflicts"] == []
    seen.clear()
    r = check_consent(ASK, DOC, ask([{"provide_quote": "", "third_party": False, "items": [], "conflicts": []}]))
    assert len(seen) == 1 and not r["items"] and not r["unchecked"] and "찾지 못해" in view.consent_html(r)
    for quote in ("", "보유 기간: 1년", "제3자에게 제공합니다"):                          # 제공한다는 문장을 대지 못하면 '모두 누락'이라고 하지 않는다
        seen.clear()
        r = check_consent(ASK, DOC, ask([ask_form(provide=quote)]))
        assert len(seen) == 2 and not r["third_party"] and not r["items"] and not r["unchecked"]


def test_consent_view():
    r = check_consent(ASK, DOC, lambda m: ask_form(why={"verdict": "미흡", "reason": BAD, "fix": BAD}))
    page = view.consent_html(r)
    assert "<img" not in page and "&lt;img" in page and view.consent_count(r) == 1
    saved = json.loads((DATA.parent / "output" / "consent" / "mall.json").read_text(encoding="utf-8"))
    assert saved["text"] == (DATA / "inputs" / "mall_consent.txt").read_text(encoding="utf-8")
    assert view.consent_count(saved) >= 3 and "처리방침과 다름" in view.consent_html(saved)


def test_consent_failure_keeps_result():
    """동의 창 점검이 실패해도 처리방침 결과는 남는다."""
    real = route.check_consent

    def fail(*a):
        raise RuntimeError
    route.check_consent = fail
    try:
        out = route.run_check(DOC, False, "team", brain=FakeBrain(), consent=ASK)
        assert out["result"]["passed"] and out["consent"] == {"error": True} and "점검하지 못했" in view.consent_html(out["consent"])
        assert "consent" not in route.run_check(DOC, False, "team", brain=FakeBrain())
    finally:
        route.check_consent = real


def app():
    return AppTest.from_file(str(DATA.parent / "app.py"), default_timeout=60).run()


def test_app_limits():
    """실제 모델 대신 가짜로 점검한다. 한 방문 3번, 잘못된 입력, 실패할 때의 안내를 본다."""
    real, calls = route.run_check, []

    def fake(doc, ai, mode, watch=None, consent=""):
        calls.append((ai, mode))
        if "실패하는 글" in doc:
            raise RuntimeError(doc)
        return {**run_team(doc, ai, FakeBrain(), watch=watch), "mode": "team"}
    route.run_check = fake
    try:
        a = app()
        a.button(key="go").click().run()
        assert "넣어 주세요" in a.warning[0].value and not calls                           # 빈 글은 횟수를 쓰지 않는다
        a.text_area(key="text").set_value(BODY + "실패하는 글").run()
        a.button(key="go").click().run()
        assert "끝내지 못했습니다" in a.warning[0].value and "실패하는" not in a.warning[0].value and a.session_state["runs"] == 0
        a.text_area(key="text").set_value(BODY).run()
        for n in range(1, 4):
            a.button(key="go").click().run()
            assert a.session_state["runs"] == n and a.session_state["out"] and not a.warning and not a.exception
        a.button(key="go").click().run()
        assert "3번까지" in a.warning[0].value and len(calls) == 4 and calls[1] == (None, "auto")
        a.text_area(key="consent").set_value("짧다").run()
        a.button(key="go").click().run()
        assert "동의 창 문구는" in a.warning[0].value
        a.button(key="ex-mall").click().run()                                              # 한도를 넘어도 예시는 볼 수 있다
        assert a.session_state["out"]["saved"] == "모아담" and a.session_state["ai"] == "예" and not a.exception
    finally:
        route.run_check = real


def main():
    failed = 0
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_")]
    for name, test in tests:
        try:
            test()
            print("통과", name)
        except Exception:
            failed += 1
            print("실패", name)
            traceback.print_exc()
    print(f"\n{len(tests)}개 중 {len(tests) - failed}개 통과")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
