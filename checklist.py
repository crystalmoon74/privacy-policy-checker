"""처리방침 점검 항목표.

LLM이 항목을 빠뜨려도 코드가 누락을 찾을 수 있게, 무엇을 점검할지는 여기에서 정한다.
always=True 는 모든 처리방침에 있어야 하는 항목, False 는 해당하는 서비스에만 필요한 항목이다.
basis 는 data/law.json 의 조문 ID 이다.
"""

import re

ITEMS = {
    # 항상 확인
    "purpose": {"name": "처리 목적", "always": True, "basis": ["LAW-30-1"], "clause": "법 제30조제1항제1호"},
    "fields": {"name": "처리하는 개인정보 항목", "always": True, "basis": ["DEC-31-1"], "clause": "시행령 제31조제1항제1호"},
    "retention": {"name": "처리 및 보유 기간", "always": True, "basis": ["LAW-30-1"], "clause": "법 제30조제1항제2호"},
    "destruction": {"name": "파기 절차와 방법", "always": True, "basis": ["LAW-30-1", "LAW-21-1"], "clause": "법 제30조제1항제3호의2"},
    "rights": {"name": "정보주체와 법정대리인의 권리, 행사 방법", "always": True, "basis": ["LAW-30-1"], "clause": "법 제30조제1항제5호"},
    "contact": {"name": "보호책임자 또는 담당 부서와 연락처", "always": True, "basis": ["LAW-30-1"], "clause": "법 제30조제1항제6호"},
    "security": {"name": "안전성 확보 조치", "always": True, "basis": ["DEC-31-1"], "clause": "시행령 제31조제1항제3호"},
    # 해당할 때만 확인
    "third_party": {"name": "제3자 제공", "always": False, "basis": ["LAW-30-1"], "clause": "법 제30조제1항제3호"},
    "outsourcing": {"name": "처리 위탁(업무 내용과 수탁자)", "always": False, "basis": ["LAW-30-1", "LAW-26-2"], "clause": "법 제30조제1항제4호, 제26조제2항"},
    "overseas": {"name": "국외 이전의 근거와 고지 사항", "always": False, "basis": ["DEC-31-1", "LAW-28_8-1", "LAW-28_8-2"], "clause": "시행령 제31조제1항제2호, 법 제28조의8제2항"},
    "sensitive": {"name": "민감정보의 공개 가능성과 비공개 선택 방법", "always": False, "basis": ["LAW-30-1", "LAW-23-3"], "clause": "법 제30조제1항제3호의3"},
    "pseudonym": {"name": "가명정보 처리", "always": False, "basis": ["LAW-30-1"], "clause": "법 제30조제1항제4호의2"},
    "cookies": {"name": "쿠키 등 자동 수집 장치와 거부 방법", "always": False, "basis": ["LAW-30-1"], "clause": "법 제30조제1항제7호"},
    "overseas_direct": {"name": "국외에서 직접 수집할 때의 처리 국가명", "always": False, "basis": ["DEC-31-1"], "clause": "시행령 제31조제1항제4호"},
    "domestic_agent": {"name": "국내대리인", "always": False, "basis": ["LAW-31_2-1", "LAW-31_2-4"], "clause": "법 제31조의2제4항"},
}

# 처리방침 한 항목이 아니라 문서 전체에 관한 위반 유형. 사례와 법정 금액을 연결할 때 쓴다
DOCUMENT_ISSUES = {
    "no_policy": "처리방침을 정하지 않음",
    "not_public": "처리방침을 쉽게 확인할 수 있게 공개하지 않음",
    "readability": "알기 어렵거나 법정 용어와 다른 표현",
}

# AI 에이전트를 쓰는 서비스에만 더하는 항목. 근거는 「에이전틱 AI 개인정보 처리 안내서」(2026.12.)와 법령이다.
# 안내서의 점검 항목 가운데 처리방침 글로 확인할 수 있는 것만 골랐다.
#   level  의무: 해당하면 법령에 따라 공개하거나 알려야 한다 / 권고: 안내서가 바람직하다고 한 것
#   guide  data/guide.json 의 근거 ID
#   base   사례와 법정 금액을 찾을 때 쓰는 기본 항목. 없으면 None
AI_ITEMS = {
    "ai_vendor": {"name": "AI 모델·도구 회사에 맡기는 업무와 수탁자", "level": "의무", "basis": ["LAW-26-2", "LAW-30-1"],
                  "guide": ["G-3-3", "G-MALL-CS"], "base": "outsourcing", "when": "외부 AI 모델이나 상담 에이전트 운영사에 개인정보 처리를 맡길 때"},
    "ai_recipient": {"name": "에이전트가 정보를 넘기는 상대(판매자, 제휴 쇼핑몰 등)", "level": "의무", "basis": ["LAW-30-1"],
                     "guide": ["G-MALL-ORDER", "G-MALL-CS"], "base": "third_party", "when": "에이전트가 주문, 교환 등을 위해 다른 사업자에게 정보를 넘길 때"},
    "ai_additional": {"name": "동의 없이 추가로 이용·제공하는 판단 기준", "level": "의무", "basis": ["DEC-14_2-2", "DEC-14_2-1"],
                      "guide": ["G-3-4"], "base": None, "when": "동의 없는 추가 이용이나 제공이 지속적으로 일어날 때"},
    "ai_overseas": {"name": "해외 AI 모델·도구로의 국외 이전", "level": "의무", "basis": ["DEC-31-1", "LAW-28_8-1", "LAW-28_8-2"],
                    "guide": ["G-3-6"], "base": "overseas", "when": "AI 모델이나 도구의 서버가 해외에 있을 때"},
    "ai_no_consent": {"name": "동의 없이 처리하는 항목과 법적 근거의 구분", "level": "의무", "basis": ["LAW-22-3"],
                      "guide": ["G-P23-BASIS"], "base": None, "when": "계약 이행 등을 근거로 동의 없이 처리할 때. 전자우편 등으로 알릴 수도 있다"},
    "ai_decision": {"name": "자동화된 결정의 기준, 절차, 거부·설명 요구 방법", "level": "의무", "basis": ["LAW-37_2-4", "DEC-44_4-1"],
                    "guide": ["G-5-1"], "base": None, "when": "사람의 실질적인 개입 없이 고객의 권리나 의무에 영향을 주는 결정을 할 때. 상품 추천은 보통 해당하지 않는다"},
    "ai_memory": {"name": "에이전트가 기억하는 정보, 쓰는 목적, 보유 기간", "level": "권고", "basis": [],
                  "guide": ["G-4-1", "G-4-3"], "base": None, "when": "대화나 취향을 기억해 다음에 활용할 때"},
    "ai_training": {"name": "개인화 이용과 AI 모델 학습 이용의 구분", "level": "권고", "basis": [],
                    "guide": ["G-4-3"], "base": None, "when": "대화나 기억을 AI 모델 학습에도 쓸 때"},
    "ai_control": {"name": "기억한 정보의 확인·수정·삭제와 기능 끄기", "level": "권고", "basis": [],
                   "guide": ["G-4-4"], "base": None, "when": "기억 기능이 있을 때"},
    "ai_sensitive": {"name": "건강·금융 등 민감하게 여길 정보를 다룰 수 있다는 안내", "level": "권고", "basis": [],
                     "guide": ["G-P23-SENSITIVE"], "base": None, "when": "에이전트가 일하면서 이런 정보를 다룰 것으로 예상될 때"},
    "ai_autonomy": {"name": "승인 없이 실행하는 일의 범위와 멈추는 방법", "level": "권고", "basis": [],
                    "guide": ["G-5-7"], "base": None, "when": "에이전트가 주문, 취소 등을 스스로 실행할 때"},
}

# "User-Agent"나 "브라우저 에이전트"는 AI가 아니므로 세지 않는다
AI_WORDS = re.compile(r"(?<![A-Za-z])AI(?![A-Za-z])|인공\s*지능|생성형|챗봇|(?:대규모\s*)?언어\s*모델|(?<![A-Za-z])LLM(?![A-Za-z])"
                      r"|(?:상담|쇼핑|추천|예약|주문)\s*에이전트|에이전틱")


def ai_mentions(text: str) -> list:
    """처리방침에서 AI를 뜻하는 말을 찾는다."""
    return sorted({m.group(0) for m in AI_WORDS.finditer(text)})


def needs_ai_check(text: str, uses_ai=None) -> bool:
    """AI 항목을 점검할지 정한다. uses_ai: 사용자의 답(True 사용, False 사용 안 함, None 모름).

    처리방침에 AI 이야기가 없는 것이 문제일 수 있으므로, 문서보다 사용자의 답을 먼저 따른다.
    """
    return bool(ai_mentions(text)) if uses_ai is None else uses_ai


ALWAYS = [code for code, item in ITEMS.items() if item["always"]]
CONDITIONAL = [code for code, item in ITEMS.items() if not item["always"]]
ISSUE_CODES = set(ITEMS) | set(DOCUMENT_ISSUES)
