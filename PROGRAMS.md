# 프로그램 목록과 사용 목적

2026년 12월 30일 기준으로 1~5단계(자료, 비교용 입력, 에이전트 팀, 비교, 화면)의 프로그램 17개를 만들었다. 공개 주소는 https://crystalmoon74-privacy-policy-checker-app-jrjevo.streamlit.app 이다. GitHub에 올리면 앱이 코드를 받아 가지만, `app.py`가 아닌 파일을 고쳤으면 Streamlit의 Manage app에서 **Reboot app**을 눌러야 반영된다.

| 프로그램 | 사용 목적 | 읽는 것 | 만드는 것 | 모델 호출 | 상태 |
|---|---|---|---|---|---|
| `checklist.py` | 점검 항목 15개와 AI 에이전트 항목 11개, 근거를 정한다. AI 항목을 점검할지도 판단한다 | 없음 | 다른 프로그램이 쓰는 항목표 | 없음 | **완료** |
| `build_law.py` | 국가법령정보센터에서 현재 시행 중인 법과 시행령을 받아 항마다 조문 ID를 붙인다 | 법령 원문 | `data/law.json` | 없음 | **완료** |
| `check_cases.py` | 제재 사례와 법정 금액 자료의 형식, 출처, 빈칸을 검사한다 | `data/cases.json`, `data/penalties.json`, 공식 결정문 | 검사 결과 | 없음 | **완료** |
| `check_guide.py` | AI 항목의 근거를 검사하고 안내서 원문과 대조한다 | `data/guide.json`, 공식 안내서 | 검사 결과 | 없음 | **완료** |
| `check_inputs.py` | 비교용 입력의 분업안과 정답표가 문서와 맞는지 검사하고 검토표를 만든다 | `data/inputs.json`, `data/inputs/*.txt` | 검사 결과, `INPUTS.md` | 없음 | **완료** |
| `load_policy.py` | 붙여넣기, 파일(txt, md, html, pdf, docx), 링크에서 처리방침 본문을 꺼낸다. 내부망 주소를 막는다 | 사용자 입력 | 정리된 본문 | 없음 | **완료** |
| `tools.py` | 워커가 쓰는 법령 검색, 문서 안 찾기, 사례 검색, Tavily 보조 검색(점검 한 번에 3번) | `data/` 자료, Tavily | 검색 결과 | 없음 | **완료** |
| `checks.py` | 문서를 나누고, 기획의 빠진 항목, 인용, 조문 ID, 사례 ID, 금액을 검사한다. 결과에 사례와 금액을 붙인다 | 모델이 낸 결과 | 통과 여부와 이유, 최종 결과 | 없음 | **완료** |
| `graph.py` | 기획, 워커, 점검, 종합을 잇는 에이전트 팀 | 처리방침 본문 | 점검 결과와 `output/runs/*.json` 실행 기록 | 사용 | **완료** |
| `baseline.py` | 같은 조건의 단일 에이전트 | 처리방침 본문, 팀이 쓴 호출 수 | 점검 결과와 실행 기록 | 사용 | **완료** |
| `route.py` | 문서 길이로 단일과 팀 중 하나를 고른다(2,000자 기준) | 처리방침 본문 | 점검 결과 | 고른 방식이 사용 | **완료** |
| `consent.py` | 제3자 제공 동의 창의 문구에 법 제17조제2항의 다섯 가지가 있는지, 처리방침과 다른 곳이 있는지 점검한다 | 동의 창 문구, 처리방침 | 점검 결과. 직접 실행하면 `output/consent/mall.json` | 사용 | **완료** |
| `trim_runs.py` | 공개할 실행 기록에서 웹 검색으로 받은 글을 인용한 문장만 남긴다 | `output/` | 줄인 실행 기록 | 없음 | **완료** |
| `compare.py` | 두 방식을 실행하고 채점한다. 이름을 가린 읽기용 문서도 만든다 | 정답표, 실행 기록 | 1차 `output/compare/`, 2차 `output/compare2/`와 각 csv | `run`만 사용 | **완료** |
| `view.py` | 결과를 화면 조각과 내려받는 보고서로 바꾼다. 진행 카드와 시간 막대도 만든다 | 점검 결과 | HTML, 마크다운 | 없음 | **완료** |
| `app.py` | 웹 화면. 입력, 사용 한도, 진행 표시, 결과를 맡는다 | 사용자 입력 | 화면 | `route.py`를 거쳐 사용 | **완료** |
| `run_tests.py` | 자동 테스트를 실행한다 | 전체 코드 | 테스트 결과 | 없음 | **완료**(테스트 50개) |

## 실행 방법

| 명령 | 하는 일 |
|---|---|
| `python build_law.py` | 받아 둔 원문으로 `data/law.json`을 다시 만든다 |
| `python build_law.py --refresh` | 법령을 새로 받아 만든다. 법이 바뀌면 실행한다 |
| `python check_cases.py` | 자료의 형식과 연결을 검사한다 |
| `python check_cases.py --source` | 공식 결정문 24건을 다시 받아 번호, 날짜, 회사명, 금액, 인용문을 대조한다(약 15초) |
| `python check_guide.py --source` | 안내서의 쪽, 의무·권고 구분, 구절을 공식 뷰어와 대조한다 |
| `python check_inputs.py --write` | 정답표를 검사하고 `INPUTS.md`를 다시 만든다. 정답표를 고칠 때마다 실행한다 |
| `python graph.py data/inputs/app.txt --ai no` | 에이전트 팀을 한 번 실행한다. `--ai`는 yes, no, unknown. **OpenAI와 Tavily 사용량이 든다** |
| `python compare.py run` | 두 방식을 3번씩 실행한다. 이미 있는 기록은 건너뛴다. **사용량이 든다** |
| `python compare.py score` | 저장된 기록을 다시 채점한다 |
| `python -m streamlit run app.py --server.address localhost` | 웹 화면을 이 PC에서 연다. 점검하기를 누르면 **사용량이 든다**. 코드를 고치면 서버를 다시 켠다 |
| `python run_tests.py` | 자동 테스트. 인터넷과 API 키가 필요 없다 |

Windows에서 한글이 깨지면 먼저 `$env:PYTHONUTF8=1`을 실행한다.

필요한 라이브러리는 `pip install -r requirements.txt`로 설치한다. 키는 `.env`나 환경 변수의 `OPENAI_API_KEY`, `TAVILY_API_KEY`에서 읽는다.

설정 파일: `.streamlit/config.toml`(색, 글꼴, 파일 5MB, 오류 내용 숨김), `.claude/launch.json`(Claude 앱의 미리보기용).

## 자료

| 파일 | 내용 | 만드는 방법 |
|---|---|---|
| `data/law.json` | 법 117개 항(2026-09-11 시행), 시행령 27개 항(2026-12-29 시행) | `build_law.py` |
| `data/cases.json` | 공식 결정문 24건 | Claude가 결정문을 읽고 작성, `check_cases.py --source`로 대조 |
| `data/guide.json` | 에이전틱 AI 안내서 근거 12건(요약과 쪽 번호) | Claude가 안내서를 읽고 작성, `check_guide.py --source`로 대조 |
| `data/inputs/*.txt` | 가상 회사 5곳의 처리방침 | Claude가 실제 처리방침의 구조를 참고해 새로 작성 |
| `data/inputs.json` | 분업안과 정답표 | Claude가 초안을 쓰고 `check_inputs.py`로 검사. 앞의 3개는 사용자가 2026-12-30에 확정, 다옴과 이룸나루는 검토 없이 정답으로 쓰기로 함(D-24) |
| `data/penalties.json` | 위반 유형별 법정 상한 8건 | Claude가 조문을 읽고 작성, `check_cases.py`로 조문과 대조 |
