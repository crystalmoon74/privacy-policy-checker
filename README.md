# 개인정보처리방침 점검팀

**공개 주소:** https://crystalmoon74-privacy-policy-checker-app-jrjevo.streamlit.app

처리방침을 넣으면 AI 에이전트 팀이 「개인정보 보호법」과 시행령을 바탕으로 빠지거나 부족한 곳, 고칠 방법, 비슷한 제재 사례와 금액을 알려 줍니다. 법률 자문이 아닙니다.

문서가 2,000자 이상이면 LangGraph 오케스트레이터-워커 팀이, 더 짧으면 단일 에이전트가 점검합니다. 제3자 제공 동의 창의 문구를 함께 넣으면 법 제17조제2항의 다섯 가지도 점검합니다.

## 실행

```
pip install -r requirements.txt
python -m streamlit run app.py
```

`.env`나 환경 변수에 `OPENAI_API_KEY`, `TAVILY_API_KEY`를 넣습니다. `python run_tests.py`는 키와 인터넷 없이 실행됩니다.

## 문서

| 파일 | 내용 |
|---|---|
| [REPORT.md](REPORT.md) | 과제 보고서: 구조, 비교, 판단, 화면 |
| [PRD.md](PRD.md) | 기획, 분업, 점검 항목, 화면 |
| [PROGRAMS.md](PROGRAMS.md) | 프로그램 목록과 실행 방법 |
| [INPUTS.md](INPUTS.md) | 비교용 입력, 사람이 나눈 분업, 정답표 |
| [TEST_LOG.md](TEST_LOG.md) | 테스트와 비교 결과 |
| [DECISIONS.md](DECISIONS.md) | 논의와 결정 |

예시와 비교에 쓴 회사(하루조각, 모아담, 누비온, 다옴, 이룸나루)는 모두 가상입니다. 제재 사례는 개인정보보호위원회의 공개 결정문에서 확인했습니다. 공개한 실행 기록에서는 웹 검색으로 받은 글을 인용한 문장만 남기고 줄였습니다.
