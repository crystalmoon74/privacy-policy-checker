"""문서 길이를 보고 단일 에이전트와 팀 중 하나를 고른다. 모델이 아니라 코드가 정한다.

    from route import run_check
    out = run_check(doc, uses_ai)               길이에 따라 고른다
    out = run_check(doc, uses_ai, mode="team")  사용자가 직접 고른다
"""
from concurrent.futures import ThreadPoolExecutor

from baseline import run_single
from consent import check_consent
from graph import run_team

# 2차 비교에서 917자는 두 방식이 같았고 3,129자부터는 팀이 더 많이 찾았다. 두 길이의 가운데쯤이다(DECISIONS.md D-22)
TEAM_FROM = 2000
# 단일 에이전트의 도구 호출 상한. 비교 때 가장 짧은 문서에서 쓴 수준이다
SINGLE_LIMITS = {"search_law": 5, "search_policy": 8, "search_cases": 5, "search_web": 3}


def choose_mode(doc: str) -> str:
    return "team" if len(doc.strip()) >= TEAM_FROM else "single"


def run_check(doc: str, uses_ai=None, mode: str = "auto", watch=None, consent: str = "", **parts) -> dict:
    """consent 에 동의 창 문구를 주면 처리방침 점검과 동시에 점검해 out["consent"]에 담는다."""
    if mode not in ("auto", "single", "team"):
        raise ValueError(f"없는 방식: {mode}")
    chosen = choose_mode(doc) if mode == "auto" else mode
    with ThreadPoolExecutor(1) as pool:
        side = pool.submit(check_consent, consent, doc) if consent else None
        out = run_team(doc, uses_ai, watch=watch, **parts) if chosen == "team" else run_single(doc, uses_ai, SINGLE_LIMITS, **parts)
        out = {**out, "mode": chosen, "auto": mode == "auto"}
        if side:
            try:
                out["consent"] = side.result()
            except Exception:   # 동의 창 점검이 실패해도 처리방침 결과는 보여 준다
                out["consent"] = {"error": True}
    return out
