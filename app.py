"""개인정보 처리방침 점검팀의 웹 화면.

    python -m streamlit run app.py --server.address localhost

키는 .env, 환경 변수, 또는 배포한 곳의 비밀 설정(OPENAI_API_KEY, TAVILY_API_KEY)에서 읽는다.
입력한 글과 결과는 방문자의 세션에만 두고 파일이나 로그에 남기지 않는다.
"""
import datetime
import json
import os
import threading
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).parent
MAX_PER_SESSION, MAX_PER_DAY = 3, 50

st.set_page_config(page_title="개인정보처리방침 점검팀", page_icon=":material/fact_check:", layout="wide", initial_sidebar_state="collapsed")
for name in ("OPENAI_API_KEY", "TAVILY_API_KEY"):
    try:
        os.environ.setdefault(name, st.secrets[name])
    except (FileNotFoundError, KeyError):
        pass

import route                                                                              # noqa: E402
from check_cases import load                                                              # noqa: E402
import consent                                                                            # noqa: E402
from load_policy import FILES, MAX_CHARS, PolicyError, clean, from_file, from_link, from_text    # noqa: E402
from view import NOTICE, Progress, card_html, consent_count, consent_html, consent_tip, fold, process_html, readable, report, rest_html, split_cards, summary_html   # noqa: E402

GUIDE_URL = "https://www.korea.kr/briefing/pressReleaseView.do?newsId=156795550"
EXAMPLES = [("app", "single", "작은 일기 앱"), ("mall", "team", "AI 도우미가 있는 쇼핑몰"), ("platform", "team", "여러 서비스를 묶은 플랫폼")]
AI = {"모름": None, "예": True, "아니요": False}
MODE = {"자동": "auto", "빠른 점검": "single", "팀 점검": "team"}

CSS = """<style>
:root{--pt:#147a2b;--pop:#c5f2b8;--ink:#10231a;--amber:#ffb84d}
.stApp{--hot:light-dark(#147a2b,#8fdb9a);--tint:light-dark(#edf8ee,#16261c);--rule:color-mix(in srgb,currentColor 18%,transparent)}
.block-container{max-width:1080px;padding:1.2rem 1.5rem 3rem}
.stApp h1,.stApp h2,.stApp h3,.stApp h4,.stApp p,.stApp li{word-break:keep-all;overflow-wrap:anywhere}
.brand{font-weight:700;letter-spacing:-.02em;font-size:1.05rem}
.brand b{color:var(--hot)}
.st-key-hero{background:var(--pt);border-radius:36px;padding:clamp(2rem,5vw,3.8rem) clamp(1rem,4vw,3rem) clamp(1.4rem,4vw,2.6rem)}
.st-key-hero .head{color:#fff;text-align:center}
.st-key-hero h1{font-size:clamp(2rem,5.2vw,3.6rem);font-weight:750;letter-spacing:-.035em;line-height:1.12;margin:0;padding:0;color:#fff;text-wrap:balance}
.st-key-hero .head p{font-size:1.08rem;margin:.8rem 0 .4rem;color:#fff}
.st-key-hero mark{background:var(--pop);color:var(--ink);border-radius:.22em;padding:0 .16em;display:inline-block;line-height:1.2;margin-right:.06em;transform:rotate(-4deg)}
.st-key-panel{background:light-dark(#fff,#0e1712);border-radius:28px;padding:1.3rem clamp(1rem,3vw,1.7rem);max-width:820px;margin:0 auto}
.st-key-panel textarea,.st-key-panel [data-baseweb=textarea]{border-radius:18px!important}
[data-testid=stButtonGroup] [role=radio][aria-checked=true]{background:var(--pt)!important;border-color:var(--pt)!important}
[data-testid=stButtonGroup] [role=radio][aria-checked=true] p{color:#fff!important;font-weight:650}
.st-key-go button{background:var(--pop);border-color:var(--pop);min-height:3rem}
.st-key-go button p{color:var(--ink);font-weight:700;font-size:1.05rem}
.st-key-go button:hover{background:#b2eaa2;border-color:#b2eaa2}
.stApp button:focus-visible,.stApp summary:focus-visible,.stApp a:focus-visible{outline:3px solid var(--hot);outline-offset:2px}
.st-key-examples{gap:.5rem;justify-content:center;margin-top:.4rem}
.st-key-examples button:hover{border-color:var(--hot);color:var(--hot)}
.small{font-size:.88rem;opacity:.8;line-height:1.55;margin:0}
.sum{margin:2.2rem 0 .4rem}
.sum h2,h2.part{font-size:clamp(1.5rem,3vw,2.1rem);letter-spacing:-.03em;margin:0;padding:0;line-height:1.25}
h2.part{font-size:1.45rem;margin:2.2rem 0 .2rem}
.sum>p{font-size:1.12rem;line-height:1.65;margin:.7rem 0 1.1rem;max-width:46em}
.stApp .count{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:.6rem}
.count li{background:var(--tint);border-radius:20px;padding:.8rem 1rem;margin:0;display:flex;flex-direction:column}
.count b{font-size:1.7rem;line-height:1.15;font-variant-numeric:tabular-nums}
.count span{font-weight:650}.count small{opacity:.78}
.card{background:var(--tint);border-radius:24px;padding:1.4rem clamp(1.1rem,3vw,1.7rem);margin:.8rem 0;line-height:1.62}
.card h3{font-size:1.28rem;letter-spacing:-.02em;line-height:1.35;margin:.7rem 0 .1rem;padding:0}
.card .items{font-size:.9rem;opacity:.78;margin:0}
.card h4,.box h4{font-size:.92rem;margin:1rem 0 .25rem;padding:0;color:var(--hot);letter-spacing:0}
.card p,.box p{margin:.2rem 0}
.card ul,.card ol,.box ul,.box ol{margin:.2rem 0;padding-left:1.2rem}
.card li,.box li{margin:.25rem 0;font-size:inherit}
.card blockquote{margin:.35rem 0;padding:.1rem 0 .1rem .9rem;border-left:3px solid var(--hot);opacity:1;color:inherit}
.card .fix{background:light-dark(#fff,#0e1712);border-radius:16px;padding:.7rem 1rem}
.tags{display:flex;flex-wrap:wrap;gap:.4rem}
.tag{display:inline-block;border-radius:999px;padding:.12em .75em;font-size:.84rem;font-weight:650;background:var(--pop);color:var(--ink)}
.tag.v{background:var(--ink);color:#fff}
.tag.high{background:var(--amber)}
.tag.line{background:transparent;color:inherit;border:1px solid var(--rule)}
.stApp details{border-top:1px solid var(--rule);margin-top:.7rem;padding-top:.55rem}
.box details:first-child{border-top:0}
.stApp summary{cursor:pointer;font-weight:650;padding:.25rem 0}
.in{padding:.2rem 0 .5rem}
.stApp .five{list-style:none;padding:0;margin:0}.five>li{padding:.9rem 0;border-top:1px solid var(--rule)}.five>li:first-child{border-top:0;padding-top:0}
.law{white-space:pre-line;font-size:.93rem}
.card a,.box a,.small a{color:var(--hot);text-decoration:underline;text-underline-offset:3px}
.case{border:1px solid var(--rule);border-radius:18px;padding:.9rem 1.1rem;margin:.6rem 0}
.case h4{color:inherit;font-size:1.03rem;margin:.5rem 0 .2rem}
.prog{margin-top:1.4rem}
.stApp .steps{list-style:none;display:flex;flex-wrap:wrap;gap:.5rem;padding:0;margin:0 0 1rem}
.steps li{border:1px solid var(--rule);border-radius:999px;padding:.3em 1em;margin:0}
.steps .on{background:var(--pt);color:#fff;border-color:var(--pt);font-weight:650}
.steps .ok{background:var(--pop);color:var(--ink);border-color:var(--pop)}
.stApp .workers{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:.7rem}
.workers li{background:var(--tint);border:2px solid transparent;border-radius:20px;padding:.9rem 1.1rem;margin:0;display:flex;flex-direction:column;gap:.2rem}
.workers .run{border-color:var(--hot)}
.workers .run span{animation:blink 1.6s ease-in-out infinite}
.workers span{color:var(--hot);font-weight:650}.workers small{opacity:.78}
@keyframes blink{50%{opacity:.45}}
@media(prefers-reduced-motion:reduce){.workers .run span{animation:none}}
.stApp .box .bars{list-style:none;padding:0;margin:1rem 0}
.bars li{display:grid;grid-template-columns:minmax(110px,230px) 1fr 44px;gap:.7rem;align-items:center;margin:.4rem 0;font-size:.92rem}
.bars i{display:block;height:14px;border-radius:7px;background:var(--tint)}
.bars i b{display:block;height:14px;border-radius:7px;background:var(--hot)}
.bars i .again{background:var(--amber)}
.bars small{text-align:right;font-variant-numeric:tabular-nums}
.foot{margin-top:3rem;padding-top:1rem;border-top:1px solid var(--rule)}
[data-testid=stHeader]{background:transparent}
[data-testid=stHeader],[data-testid=stToolbar]{pointer-events:none}
[data-testid=stToolbarActions],[data-testid=stMainMenu]{pointer-events:auto}
.stApp:has([data-testid=stToolbarActionButton]) .block-container{padding-top:3.6rem;padding-bottom:5.5rem}
@media(max-width:640px){.block-container{padding:.8rem .9rem 2rem}.st-key-hero{border-radius:28px;padding-inline:.7rem}.bars li{grid-template-columns:1fr 40px}.bars li i{grid-row:2;grid-column:1/-1}}
</style>"""


class Shared:
    """모든 방문자가 함께 쓰는 하루 점검 수. 글이나 결과는 담지 않는다."""

    def __init__(self):
        self.lock, self.day, self.count = threading.Lock(), None, 0

    def take(self) -> bool:
        today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()
        with self.lock:
            if self.day != today:
                self.day, self.count = today, 0
            if self.count >= MAX_PER_DAY:
                return False
            self.count += 1
            return True


@st.cache_resource
def shared() -> Shared:
    return Shared()


@st.cache_data
def example(name: str, kind: str) -> tuple:
    row = next(r for r in load("inputs.json") if r["id"] == name)
    text = (ROOT / "data" / row["file"]).read_text(encoding="utf-8")
    out = json.loads((ROOT / "output" / "compare2" / f"{kind}-{name}-2.json").read_text(encoding="utf-8"))
    ask = ROOT / "data" / "inputs" / f"{name}_consent.txt"      # 쇼핑몰 예시에만 있다
    if ask.exists():
        out["consent"] = json.loads((ROOT / "output" / "consent" / f"{name}.json").read_text(encoding="utf-8"))
    return text, {**out, "mode": kind, "saved": row["company"]}, row["uses_ai"], ask.read_text(encoding="utf-8") if ask.exists() else ""


def html(body: str, box: bool = False) -> None:
    st.html(f'<div class="box">{body}</div>' if box else body)


def pick_example(name: str, kind: str) -> None:
    text, out, ai, ask = example(name, kind)
    st.session_state.update(way="붙여넣기", text=text, consent=ask, ai=next(k for k, v in AI.items() if v is ai), out=out, error="")


def read_input() -> str:
    way = st.session_state.get("way") or "붙여넣기"
    if way == "파일":
        f = st.session_state.get("file")
        if not f:
            raise PolicyError("개인정보처리방침 파일을 올려 주세요.")
        return from_file(f.name, f.getvalue())
    return from_link(st.session_state.get("url", "")) if way == "링크" else from_text(st.session_state.get("text", ""))


def read_consent() -> str:
    text = clean(st.session_state.get("consent") or "")
    if text and not consent.MIN_CHARS <= len(text) <= consent.MAX_CHARS:
        raise PolicyError(f"동의 창 문구는 {consent.MIN_CHARS}자부터 {consent.MAX_CHARS:,}자까지 넣을 수 있습니다. 점검하지 않으려면 비워 주세요.")
    return text


def start(place) -> None:
    """입력을 읽고 한도를 확인한 뒤 점검한다. 문제가 있으면 안내 문장만 남긴다."""
    st.session_state.update(out=None, error="")
    try:
        with place, st.spinner("개인정보처리방침을 읽는 중입니다"):
            asked = read_consent()
            doc = read_input()
    except PolicyError as err:
        st.session_state.error = str(err)
        return
    if st.session_state.get("runs", 0) >= MAX_PER_SESSION:
        st.session_state.error = f"한 번 방문에 {MAX_PER_SESSION}번까지 점검할 수 있습니다. 예시 결과는 계속 볼 수 있습니다."
        return
    if not shared().take():
        st.session_state.error = "오늘 점검할 수 있는 횟수를 모두 썼습니다. 내일 다시 찾아 주세요. 예시 결과는 계속 볼 수 있습니다."
        return
    st.session_state.runs = st.session_state.get("runs", 0) + 1
    mode = MODE[st.session_state.get("mode") or "자동"]
    team = (route.choose_mode(doc) if mode == "auto" else mode) == "team"
    with place.container():
        progress, spot = Progress(), st.empty()

        def watch(news):
            progress.update(news)
            spot.html(progress.html())
        if team:
            spot.html(progress.html())
        try:
            with st.spinner("팀이 점검하고 있습니다. 보통 1~2분 걸립니다" if team else "점검하고 있습니다. 보통 1분 안에 끝납니다"):
                out = route.run_check(doc, AI[st.session_state.get("ai") or "모름"], mode, watch=watch, consent=asked)
            r = out["result"]
            if not (r["problems"] or r["passed"]):   # 모든 워커가 실패한 결과를 '문제 없음'처럼 보여 주지 않는다
                raise RuntimeError
            st.session_state.out = out
        except Exception as err:   # 글이 새지 않게 오류의 종류만 남긴다
            print("점검 실패:", type(err).__name__)
            st.session_state.runs -= 1
            st.session_state.error = "점검을 끝내지 못했습니다. 잠시 뒤에 다시 시도해 주세요."
    place.empty()


def show(out: dict) -> None:
    out = readable(out)
    r, s = out["result"], out["stats"]
    html(summary_html(r))
    how = "팀 점검" if out["mode"] == "team" else "빠른 점검"
    made = f"{out['saved']}는 가상 회사이며, 2026년 12월 30일에 미리 실행해 둔 결과입니다. 직접 실행하려면 위의 점검하기를 누르세요. " if out.get("saved") else ""
    html(f'<p class="small">{made}{how} · {len(out["doc"]):,}자 · {s["seconds"]:.0f}초. <b>{NOTICE}</b></p>')
    st.download_button("결과 내려받기", report(out), "개인정보처리방침_점검결과.md", "text/markdown", icon=":material/download:", on_click="ignore")
    fix, ask, ai = split_cards(r["problems"])
    parts = [("고칠 곳", "", fix), ("AI 에이전트 점검", f'<a href="{GUIDE_URL}" target="_blank" rel="noopener">에이전틱 AI 개인정보 처리 안내서</a>(개인정보보호위원회, 2026.12.)와 법령을 바탕으로 봤습니다. '
                              "접근 권한이나 실행 기록 같은 내부 운영은 개인정보처리방침으로 알 수 없어 점검하지 않았습니다.", ai),
                              ("확인할 곳", "문서만으로는 해당하는지 알 수 없는 내용입니다.", ask)]
    high = [any(c["priority"] == "높음" for c in p[2]) for p in parts]
    if high[1] and not high[0]:   # 우선순위가 높은 문제가 AI 쪽에만 있으면 먼저 보여 준다
        parts[0], parts[1] = parts[1], parts[0]
    n = 0
    for title, sub, cards in parts:
        if cards or (r["ai"] and title.startswith("AI")):
            html(f'<h2 class="part">{title} {len(cards)}</h2>' + (f'<p class="small">{sub}</p>' if sub else ""))
        for c in cards:
            n += 1
            html(card_html(c, n))
    c = out.get("consent")
    if c:
        html(f'<h2 class="part">동의 창 점검 {consent_count(c)}</h2><p class="small">개인정보처리방침이 아니라 제3자 제공 동의를 받는 화면의 문구입니다. 위의 개수에는 넣지 않았습니다. '
             '법 제75조에 이 고지만을 따로 정한 과태료 항목이 없어 금액은 붙이지 않았습니다.</p>')
        html(consent_html(c))
    html('<h2 class="part">나머지 항목</h2>')
    html(rest_html(r) + ("" if c else consent_tip(r)), box=True)
    if r["web_note"]:
        html(f'<p class="small">{r["web_note"]}. 확인된 사례만으로 점검했습니다.</p>')
    html(fold("팀이 일한 과정" if out["mode"] == "team" else "점검한 과정", process_html(out)), box=True)
    with st.expander("점검한 글 보기"):
        st.text(out["doc"])


html(CSS)
html('<div class="brand">개인정보처리방침 <b>점검팀</b></div>')
with st.container(key="hero"):
    html('<div class="head"><h1>개인정보처리방침에서<br><span style="white-space:nowrap"><mark>놓친 곳</mark>을</span> 찾아드려요!</h1><p>개인정보 보호법과 실제 제재 사례를 바탕으로 AI 에이전트 팀이 점검합니다.</p></div>')
    with st.container(key="panel"):
        st.session_state.setdefault("way", "붙여넣기")
        st.session_state.setdefault("ai", "모름")
        st.session_state.setdefault("mode", "자동")
        way = st.segmented_control("넣는 방법", ["붙여넣기", "파일", "링크"], key="way", label_visibility="collapsed", required=True)
        if way == "파일":
            st.file_uploader("개인정보처리방침 파일(5MB까지)", type=list(FILES), key="file")
        elif way == "링크":
            st.text_input("개인정보처리방침 링크", key="url", placeholder="https://회사주소/privacy")
        else:
            st.text_area("개인정보처리방침 본문", key="text", height=190, placeholder=f"개인정보처리방침 전체를 붙여넣어 주세요. {MAX_CHARS // 10000}만 자까지 점검할 수 있습니다.")
        left, right = st.columns(2)
        left.segmented_control("이 서비스는 AI 상담이나 AI 도우미를 쓰나요?", list(AI), key="ai", required=True,
                               help="쓰는데 개인정보처리방침에 없으면 그것이 문제일 수 있습니다. 모르면 글에서 AI를 뜻하는 말을 찾아 정합니다.")
        right.segmented_control("점검 방식", list(MODE), key="mode", required=True,
                                help=f"자동은 {route.TEAM_FROM:,}자부터 팀 점검을 씁니다. 팀 점검은 여러 에이전트가 나눠 보고, 빠른 점검은 에이전트 하나가 봅니다.")
        with st.expander("동의 창 문구도 점검하기(선택)", expanded=bool(st.session_state.get("consent"))):
            st.text_area("제3자 제공 동의 창의 문구", key="consent", height=150, placeholder="가입이나 주문 화면에서 다른 회사에 정보를 제공하는 것에 동의를 받는 문구를 붙여넣어 주세요.",
                         help="동의받을 때 알려야 할 다섯 가지가 있는지, 개인정보처리방침과 내용이 같은지 봅니다.")
        go = st.button("점검하기", type="primary", key="go", width="stretch")
        place = st.empty()   # 진행 상황과 안내는 누른 버튼 바로 아래에 보인다
        html('<p class="small">글은 점검을 위해 OpenAI로 보내며 이 사이트에는 저장하지 않습니다. 웹 검색(Tavily)에는 위반 유형만 보냅니다. 이용자 명단 같은 실제 개인정보는 넣지 마세요.</p>')
with st.container(key="examples", horizontal=True):
    for name, kind, label in EXAMPLES:
        st.button(f"예시: {label}", key=f"ex-{name}", on_click=pick_example, args=(name, kind))

result = st.empty()          # 새로 점검하는 동안 이전 결과가 남아 있지 않게 먼저 비운다
if go:
    start(place)
if st.session_state.get("error"):
    place.warning(st.session_state.error, icon=":material/info:")
elif go and st.session_state.get("out"):
    place.success("점검이 끝났습니다. 아래에서 결과를 확인하세요.", icon=":material/check:")
if st.session_state.get("out"):
    with result.container():
        show(st.session_state.out)
html(f'<div class="foot small"><p>{NOTICE}</p><p>법령은 2026년 12월 30일에 확인한 시행본, 제재 사례는 같은 날 공식 결정문으로 확인한 24건입니다. '
     "개인정보처리방침 글만 보므로 회사가 실제로 어떻게 운영하는지는 판단하지 않습니다.</p></div>")
