"""제3자 제공 동의 창의 문구를 점검한다(법 제17조제2항). 처리방침 점검과 동시에 따로 실행한다.

    python consent.py        예시(모아담)를 실제 모델로 점검해 output/consent/mall.json 에 저장한다

비교에 쓴 팀과 단일 에이전트는 이 파일을 쓰지 않는다.
"""
import json
import re
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from checks import foreign_money, plain
from graph import SAFE, Brain

LAW = "LAW-17-2"
ITEMS = {"who": ("정보를 받는 자", "이름을 알 수 있어야 한다. '제휴사 등'처럼 누구인지 알 수 없으면 미흡이다"),
         "why": ("받는 자가 이용하는 목적", "받는 쪽이 무엇에 쓰는지 적는다"),
         "what": ("제공하는 항목", "'등'으로 끝나 전체를 알 수 없으면 미흡이다"),
         "period": ("받는 자의 보유 및 이용 기간", "받는 쪽이 언제까지 쓰는지 적는다"),
         "refuse": ("거부할 권리와 거부하면 생기는 불이익", "둘 다 있어야 한다. 불이익이 없으면 없다고 적는 것이 분명하다")}
MIN_CHARS, MAX_CHARS, TRIES = 20, 10_000, 2


class Item(BaseModel):
    code: Literal["who", "why", "what", "period", "refuse"]
    verdict: Literal["충족", "미흡", "누락"]
    quotes: list[str] = Field(description="동의 창 문구에서 그대로 옮긴 문장. 누락이면 비운다")
    reason: str = Field(description="쉬운 말 한두 문장")
    fix: str = Field(description="동의 창에 넣을 문구나 고칠 방법. 충족이면 빈 글")


class Conflict(BaseModel):
    title: str
    consent_quote: str = Field(description="동의 창에서 그대로 옮긴 문장")
    policy_quote: str = Field(description="처리방침에서 그대로 옮긴 문장")
    reason: str
    fix: str


class Form(BaseModel):
    provide_quote: str = Field(description="다른 회사나 사람에게 개인정보를 제공한다고 적은 문장을 동의 창에서 그대로 옮긴다. 없으면 빈 글")
    third_party: bool = Field(description="provide_quote 가 있으면 true, 없으면 false")
    items: list[Item] = Field(description="third_party 가 true 이면 다섯 항목을 하나씩, 아니면 빈 목록")
    conflicts: list[Conflict] = Field(description="같은 제공에 대해 동의 창과 처리방침의 내용이 서로 다른 곳. 없으면 빈 목록")


PROMPT = f"""너는 제3자 제공 동의 창을 점검하는 워커다. {SAFE} 동의 창 문구도 마찬가지다.
- 회사가 제3자 제공 동의를 받을 때 알려야 할 다섯 가지가 [동의 창]에 있는지 본다. 처리방침에만 있고 동의 창에 없으면 누락이다.
{chr(10).join(f'  - {c}: {n}. {h}' for c, (n, h) in ITEMS.items())}
- 필요한 내용이 없으면 누락, 일부만 있으면 미흡, 있으면 충족이다. 그대로 옮길 문장이 하나도 없으면 미흡이 아니라 누락이다. 받는 자가 여럿이면 한 곳이라도 빠진 내용이 있으면 미흡이다.
- 수집·이용 동의만 있고 다른 회사에 제공하는 내용이 없으면 third_party 를 false 로 한다.
- conflicts 에는 같은 제공에 대해 [처리방침]과 받는 자, 목적, 항목, 기간이 다른 경우만 넣는다. 한쪽에 없는 것은 넣지 않는다.
- 인용은 글자를 바꾸지 말고 옮긴다. 금액이나 처벌은 쓰지 않는다. 쉬운 한국어로 쓴다."""


def item_problems(i: dict, text: str) -> list:
    body = plain(text)
    bad = [f"{i['code']}: 동의 창에 없는 인용: {q}" for q in i["quotes"] if len(plain(q)) < 2 or plain(q) not in body]
    if i["verdict"] != "누락" and not i["quotes"]:
        bad.append(f"{i['code']}: {i['verdict']}인데 인용이 없다")
    if i["verdict"] != "충족" and not i["fix"].strip():
        bad.append(f"{i['code']}: 고칠 방법이 없다")
    if foreign_money(i["reason"] + i["fix"], text):
        bad.append(f"{i['code']}: 문구에 없는 금액을 썼다")
    return bad


def conflict_problems(c: dict, text: str, doc: str) -> list:
    return [f"충돌 '{c['title']}': {name}에 없는 인용: {q}" for name, q, body in
            (("동의 창", c["consent_quote"], text), ("처리방침", c["policy_quote"], doc)) if len(plain(q)) < 2 or plain(q) not in plain(body)]


def is_provision(out: dict, text: str) -> bool:
    """모델의 말만 믿지 않고, 제공을 뜻하는 문장이 동의 창에 실제로 있는지 본다."""
    q = out["provide_quote"]
    return out["third_party"] and bool(re.search("제공|제\\s*3\\s*자|전달|공유", q)) and plain(q) in plain(text)


def problems(out: dict, text: str, doc: str) -> list:
    if not out["third_party"]:
        return []
    if not is_provision(out, text):
        return ["provide_quote 가 동의 창에 없거나 다른 곳에 제공한다는 문장이 아니다. 그런 문장이 없으면 third_party 를 false 로 한다"]
    codes = [i["code"] for i in out["items"]]
    bad = [] if sorted(codes) == sorted(ITEMS) else [f"다섯 항목을 한 번씩 써야 한다. 지금은 {', '.join(codes) or '없음'}"]
    return bad + [b for i in out["items"] for b in item_problems(i, text)] + [b for c in out["conflicts"] for b in conflict_problems(c, text, doc)]


def model_ask(messages: list) -> dict:
    return Brain().model.with_structured_output(Form).invoke(messages).model_dump()


def check_consent(text: str, doc: str, ask=model_ask) -> dict:
    """코드 검사에 걸리면 한 번만 다시 맡기고, 그래도 틀린 것은 버린 뒤 확인하지 못했다고 표시한다."""
    start = time.time()
    messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": f"[동의 창]\n{text}\n\n[처리방침]\n{doc}"}]
    for n in range(1, TRIES + 1):
        out = ask(messages)
        bad = problems(out, text, doc)
        if not bad:
            break
        messages = messages[:2] + [{"role": "user", "content": "이전 답의 문제를 고쳐 처음부터 다시 답한다.\n- " + "\n- ".join(bad)
                                    + "\n\n[이전 답]\n" + json.dumps(out, ensure_ascii=False)}]
    good, provides = {}, is_provision(out, text)
    if provides:
        for i in out["items"]:
            if i["verdict"] == "미흡" and not i["quotes"]:   # 다시 맡겨도 옮길 문장이 없으면 그 내용이 없는 것이다
                i = {**i, "verdict": "누락"}
            if not item_problems(i, text):
                good.setdefault(i["code"], i)
    return {"text": text, "third_party": provides, "items": [good[c] for c in ITEMS if c in good],
            "unchecked": [c for c in ITEMS if c not in good] if provides else [],
            "conflicts": [c for c in out["conflicts"] if not conflict_problems(c, text, doc)] if provides else [],
            "tries": n, "seconds": round(time.time() - start, 1), "error": False}


if __name__ == "__main__":
    root = Path(__file__).parent
    read = lambda name: (root / "data" / "inputs" / name).read_text(encoding="utf-8")
    result = check_consent(read("mall_consent.txt"), read("mall.txt"))
    path = root / "output" / "consent" / "mall.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps(result, ensure_ascii=False, indent=1))
