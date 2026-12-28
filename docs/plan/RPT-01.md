# RPT-01 기본 결과 화면 구현 계획

> 상태: 승인 | 명세: [RPT-01.md](../specs/RPT-01.md) | 수정일: 2026-12-29

## 1. 접근 방법
백엔드는 `report` 도메인을 새로 만든다. `/analyze`는 기존 `json_body(AnalyzeRequest)`로 본문을 받고, `prepare_analysis` → `check_documents` → `check_terms`를 순서대로 부르며 두 점검의 예외를 따로 잡는다. 판정 코드는 고치지 않는다.

화면은 '분석하기'를 누르면 식별값과 요청을 세션에 두고 진행 화면을 먼저 그린 뒤, 작업 스레드에서 `/analyze`와 필요한 `/review`(R9)를 부른다. 화면 스크립트는 작업이 끝나기를 기다렸다가 식별값을 확인하고 한곳에서 결과를 반영한다. 결과 화면은 세션의 응답을 읽기만 하며, 카드 묶기(`cards.py`)와 거주지 주소 가리기(`residence.py`)는 화면과 분리한 순수 함수로 둔다.

## 2. 파일 구조

**백엔드**

| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/report/__init__.py` | 생성 | 빈 파일 |
| `backend/report/schemas.py` | 생성 | `AnalyzeResponse` |
| `backend/report/service.py` | 생성 | 분석 준비와 두 점검의 실행, 실패 처리 (R1~R3) |
| `backend/report/router.py` | 생성 | `POST /analyze` |
| `backend/main.py` | 수정 | 라우터 등록 |

**화면**

| 경로 | 구분 | 역할 |
|---|---|---|
| `frontend/api.py` | 수정 | `analyze()` 추가 |
| `frontend/state.py` | 수정 | `submit`에서 응답 반영을 함수로 나눔(R9에서도 사용). 값을 고치면 결과 삭제, 확인·승인만 바꾸면 '바뀌기 전' 표시 (R8) |
| `frontend/analysis.py` | 생성 | 분석의 시작, 작업 스레드, 식별값 확인, 결과와 실패의 반영, 화면 전환 (R5~R7, R9, R22) |
| `frontend/analysis_view.py` | 생성 | '분석하기'와 안내, '결과 보기', 진행 화면 (R4, R5, R7) |
| `frontend/cards.py` | 생성 | 신호를 카드로 묶고 정렬, `rule_id`와 `path`의 한국어 이름 (R11, R12, R14) |
| `frontend/residence.py` | 생성 | 거주지 주소 모으기와 가리기 (R15) |
| `frontend/result_view.py` | 생성 | 결과 화면의 표시 (R7~R9, R13~R21, R23) |
| `frontend/app.py` | 수정 | 검토, 진행, 결과 화면의 선택 |
| `frontend/fields_view.py` | 수정 | `HIDDEN`과 주소 모으기를 `residence.py`로 옮겨 가져다 씀. 검토용 텍스트를 지웠다는 안내 (R7) |
| `frontend/upload_view.py` | 수정 | 추출에 성공하면 결과 삭제 (R8) |

의존 방향은 `app → *_view → analysis → state → api`다. `cards.py`와 `residence.py`는 Streamlit과 다른 화면 모듈을 import하지 않는다. `report`는 `document/review`와 `analysis`를 import하고 반대 방향은 없어 순환 참조가 없다. 가장 큰 새 파일은 `result_view.py`이며 250줄 안팎으로 예상한다.

**테스트**

| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/tests/report/test_analyze_api.py` | 생성 | `/analyze` (AC1~AC5) |
| `backend/tests/integration/test_rpt01_flow.py` | 생성 | 화면과 실제 백엔드의 전체 흐름, `rule_id` 이름 (AC15, AC20, AC21) |
| `frontend/tests/samples.py`, `conftest.py` | 수정 | 가짜 백엔드에 `/analyze`와 마스킹 후보의 `addresses`, `overflow` 추가 |
| `frontend/tests/result_samples.py` | 생성 | 가상 신호와 분석 응답 |
| `frontend/tests/test_analysis.py` | 생성 | 시작, 진행, 전환, 실패, 늦은 응답 |
| `frontend/tests/test_result_validity.py` | 생성 | 결과의 삭제, 유지, 승인 자동 제거 |
| `frontend/tests/test_result_view.py` | 생성 | 카드, 안내, 근거, 조문, 날짜 |
| `frontend/tests/test_residence.py` | 생성 | 주소 가림과 '원문보기' |
| `frontend/tests/test_server.py` | 수정 | 화면 서버의 시작을 모듈 fixture로 옮기고 AC23 추가 |

## 3. 기술 결정

| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 분석 호출의 위치 | 진행 화면을 그린 뒤 작업 스레드(`threading.Thread`, `daemon=True`)에서 호출하고 `Future`를 세션에 둠 | 콜백에서 호출하면 '모두 지우기'가 막힌다. 스크립트에서 직접 호출하면 화면이 다시 실행될 때마다 `/analyze`를 또 보낸다. `ThreadPoolExecutor`는 서버 종료 때 요청이 끝나기를 기다린다 | 가정 |
| 기다리는 방법 | 0.5초마다 완료를 확인하면서 세션을 읽음 | 연결이 끊기거나 초기화되면 이전 스크립트가 바로 멈춰, 최대 10분 동안 세션을 붙들지 않는다(DOC-03의 5분 안 삭제) | 가정 |
| 이미 분석 중일 때 | 시작 함수는 아무것도 하지 않고 같은 `Future`를 계속 기다림 | 두 번 눌러도 요청은 1회다 (R5) | 가정 |
| R9의 `/review` | 같은 작업 스레드에서 이어서 호출하고 두 응답을 함께 돌려줌 | 식별값 확인과 반영이 한 번으로 끝난다 (R22) | 가정 |
| 진행 화면 | 검토·결과 화면을 `st.container()` 하나에 그리고, 분석 중에는 같은 자리에 `st.empty()`를 둠 | Streamlit은 실행이 끝날 때까지 이전 요소를 브라우저에 남긴다. 같은 자리의 묶음을 통째로 바꿔 이전 버튼을 없앤다. 실제 브라우저에서 T15로 확인한다 | 가정 |
| '바뀌기 전 결과' | 확인 체크나 승인을 바꾼 콜백에서 표시를 남김. 체크를 되돌려도 다시 분석할 때까지 유지 | 값을 비교하면 R9의 자동 제거와 사용자의 변경을 구분할 수 없다 | 가정 |
| 추출 실패로 사라진 승인 | '바뀌기 전 결과'로 표시하지 않음 | 사용자가 조건을 바꾼 것이 아니다. R9와 같은 기준이다 | 가정 |
| 주소 가림 | 글자마다 '부동산 소재지'나 '거주지'를 긴 주소부터 표시하고, 거주지로 표시된 구간만 치환. 길이가 같으면 거주지가 먼저 | 두 주소가 겹쳐도 R15의 순서를 그대로 지킨다. 단순 치환은 짧은 주소가 부동산 소재지의 일부를 지운다 | 가정 |
| '원문보기'의 초기화 | 결과 화면을 열 때마다 회차를 올려 토글의 키를 바꿈 | 이전 상태가 남지 않는다 (R23) | 가정 |
| 대상의 경로 | 근거가 없는 신호가 있어 `signal_id`의 첫 `:` 뒤를 씀 | 두 점검 모두 `rule_id:대상`으로 만든다 | 가정 |
| 화면의 항목 이름 | `cards.py`에 두고, 검토 화면의 이름과 같은지 테스트로 확인 | 검토 화면의 코드를 고치지 않는다 | 가정 |
| 서식 없는 글 | 문서, 사용자 입력, 조문, AI 설명, ID는 `st.text`로만 표시. 출처는 `st.link_button` | 접기 제목이나 `st.write`는 마크다운으로 해석된다 (R17) | 가정 |
| 두 점검의 실행 | 순서대로 | 문서 대조는 외부 호출이 없어 동시에 실행해도 빨라지지 않는다 | 가정 |

2026-12-29에 임시 스크립트로 확인한 것(Streamlit 1.69의 `AppTest`): 접힌 구역 안에 조문 접기를 넣을 수 있고, 위 방식의 진행 화면에는 '모두 지우기'만 있으며, 작업이 끝나면 요청 1회로 결과가 보인다.

**새 패키지**: 없음

**알려진 한계**
- '모두 지우기'를 눌러도 이미 시작한 작업 스레드는 멈추지 않는다. 요청 본문은 응답이 올 때까지 메모리에 남고, R9의 `/review`가 이어서 호출될 수 있다. 응답은 버린다.
- `AppTest`는 브라우저의 표시를 확인하지 못한다. 이전 버튼이 화면에서 사라지는지는 T15에서 직접 본다.

## 4. 작업 목록

테스트 이름은 `test_rpt01_ac번호_동작` 형식이다. 아래에는 파일과 AC만 적는다.

### 4.1 백엔드
- [ ] **T1** `/analyze`의 정상 응답과 잘못된 입력 (AC1, AC2, AC4)
  - 테스트: `test_analyze_api.py`. `review_samples`의 요청, `terms_samples`의 `FakeClient`와 `FakeLaws`를 재사용한다
  - 구현: `report/schemas.py`, `service.py`, `router.py`, `main.py` 등록 (R1, R2, E1, E2, E3)
- [ ] **T2** 점검의 실패와 비노출 (AC3, AC5)
  - 테스트: `test_analyze_api.py`. 표식 문자열이 로그, 콘솔, 오류 응답에 없고 새 파일이 없는지 확인한다
  - 구현: `service.py`에서 점검마다 예외를 잡아 이름과 종류만 기록. 모두 실패하거나 준비가 실패하면 E5. 준비에서 나온 `AppException`은 그대로 전달 (R2, R3, E4, E5)

### 4.2 분석의 실행과 결과의 유효성
- [ ] **T3** 분석 시작과 진행 화면 (AC6, AC7)
  - 테스트: `test_analysis.py`. AC7은 기다리는 함수를 `st.stop()`으로 바꿔 그때의 화면을 본다
  - 구현: `api.analyze`, `analysis.py`의 시작과 작업 스레드, `analysis_view.py`, `app.py`의 화면 선택 (R4, R5)
- [ ] **T4** 결과 화면으로 전환, 실패, 초기화 (AC8, AC12, AC19의 요청 실패)
  - 테스트: `test_analysis.py`
  - 구현: `analysis.py`의 반영, `result_view.py`의 뼈대와 이동 버튼, `fields_view.py`의 삭제 안내. 예상하지 못한 화면 오류에도 진행 상태를 끝낸다 (R6, R7, R10, E6)
- [ ] **T5** 늦게 도착한 응답 버리기 (AC22)
  - 테스트: `test_analysis.py`. 반영 함수에 이전 식별값의 성공, 오류, `/review` 포함 응답을 넣는다
  - 구현: `analysis.py`의 식별값 확인 (R22, E9)
- [ ] **T6** 결과의 삭제와 '바뀌기 전 결과' (AC9, AC10)
  - 테스트: `test_result_validity.py`
  - 구현: `state.py`의 `change`와 `approve`, `upload_view.py`, `result_view.py`의 안내 (R8)
- [ ] **T7** 승인의 자동 제거 (AC11)
  - 테스트: `test_result_validity.py`
  - 구현: 작업 스레드의 `/review`, `state.py`에서 나눈 반영 함수, R9의 안내 (R5, R9, E7)

### 4.3 결과의 표시
- [ ] **T8** 카드 묶기, 구역, 개수와 안내 (AC13, AC14)
  - 테스트: `test_result_view.py`
  - 구현: `cards.py`, `result_view.py`의 구역과 안내. 면책 문구는 `app.py`의 것을 그대로 쓴다 (R11, R12, R13)
- [ ] **T9** 근거의 이름과 값, 말소된 권리 (AC15)
  - 테스트: `test_result_view.py`. 백엔드의 모든 `rule_id`에 이름이 있는지는 두 쪽을 함께 import하는 `test_rpt01_flow.py`에서 확인한다
  - 구현: `cards.py`의 이름, `result_view.py`의 값 표시. `STATUS_LABELS`를 재사용한다 (R14, R19)
- [ ] **T10** 조문, AI 설명, 서식 없는 글 (AC17)
  - 테스트: `test_result_view.py`
  - 구현: `result_view.py` (R16, R17)
- [ ] **T11** 날짜, 부분 추출, 실패한 점검 (AC18, AC19의 `None` 응답)
  - 테스트: `test_result_view.py`
  - 구현: `result_view.py` (R18, R20, R21, E4)
- [ ] **T12** 거주지 주소 가림 (AC16, AC25)
  - 테스트: `test_residence.py`. 가리는 함수와 화면을 함께 확인한다
  - 구현: `residence.py`, `fields_view.py`의 import, `result_view.py`의 모든 표시에 적용 (R15, E8)
- [ ] **T13** '원문보기'의 독립 (AC24)
  - 테스트: `test_residence.py`
  - 구현: `result_view.py`의 토글과 회차 (R9, R23)

### 4.4 전체 흐름
- [ ] **T14** 화면과 실제 백엔드 (AC20, AC21)
  - 테스트: `test_rpt01_flow.py`. AC20은 가짜 LLM과 가짜 법령으로 기본 실행에 넣고, AC21은 `integration`으로 실제 DB를 읽기만 한다
  - 구현: 드러난 문제만 고친다 (R1, R6, R11~R14, R16)
- [ ] **T15** 실제 화면 서버에서 분석 중 초기화 (AC23)
  - 테스트: `test_server.py`(`integration`). 한 프로세스에 화면 서버를 하나만 만들 수 있어 기존 AC30 테스트와 fixture를 함께 쓴다
  - 구현: 드러난 문제만 고친다 (R22)
  - 확인: 브라우저에서 분석 중에 이전 버튼과 입력 칸이 보이지 않는지, '모두 지우기'가 바로 되는지 본다 (R5)

## 5. 검증 명령어
- 기능 전체: `uv run pytest -k rpt01`
- 백엔드: `uv run pytest backend/tests/report`
- 분석의 실행: `uv run pytest frontend/tests/test_analysis.py frontend/tests/test_result_validity.py`
- 결과의 표시: `uv run pytest frontend/tests/test_result_view.py frontend/tests/test_residence.py`
- 전체 흐름: `uv run pytest backend/tests/integration/test_rpt01_flow.py`
- 실제 DB(적재된 법령 필요): `uv run pytest -m integration backend/tests/integration/test_rpt01_flow.py`
- 실제 화면 서버(AC30을 포함해 최대 6분쯤): `uv run pytest -m integration frontend/tests/test_server.py`
- 기존 화면 회귀: `uv run pytest frontend/tests`
- 전체 완료 조건: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
