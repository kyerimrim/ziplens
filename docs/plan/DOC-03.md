# DOC-03 사용자 검토·수정 구현 계획

> 상태: 승인 | 명세: [DOC-03.md](../specs/DOC-03.md) | 수정일: 2026-12-28

## 1. 접근 방법
`/extract`는 업로드를 메모리에서 읽어 `extract_document`, `mask_for_review`, `structure_contract`·`structure_registry`를 문서마다 실행하고, 신원 비교 뒤 번호를 버리고 서명한 결과를 돌려준다. `/review`와 분석 준비 함수는 R7의 1~9를 실행하는 처리 함수 하나를 함께 쓰고, 분석 준비 함수만 그 뒤에 승인을 검증한다. 규칙은 관심사마다 순수 함수 모듈로 나누고 `service.py`가 순서대로 부른다. 화면은 마지막으로 검증된 응답만 세션에 두고, 입력 칸은 응답을 받을 때마다 새로 만들어 미검증 값과 섞이지 않게 한다. 백엔드 규칙, 우회·유출을 막는 보안 검증, 화면, 통합 테스트 순서로 진행한다.

## 2. 파일 구조

**백엔드**

| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/core/config.py` | 수정 | `HMAC_SECRET_KEY`와 형식 검사 |
| `backend/core/body.py` | 생성 | 본문을 한도까지만 읽는 함수, JSON 본문을 모델로 바꾸는 의존성. `/analyze`도 쓴다 |
| `backend/document/masking.py` | 수정 | 검토용 개인정보의 종류와 원문을 돌려주는 공개 함수 하나 추가(R24용). 탐지 규칙은 그대로 둔다 |
| `backend/document/router.py` | 생성 | `/extract`, `/review`. 업로드 파싱과 응답만 맡는다 |
| `backend/document/review/__init__.py` | 생성 | 빈 파일 |
| `backend/document/review/schemas.py` | 생성 | 명세 4장의 모델과 `ReviewRequest`, `AnalyzeRequest` |
| `backend/document/review/extraction.py` | 생성 | 문서별 추출, 실패 처리, 번호 폐기 (R1, R4) |
| `backend/document/review/identity.py` | 생성 | 신원 비교와 결과 재검증 (R3, R5, R6) |
| `backend/document/review/tokens.py` | 생성 | 서명과 검증, 만료 (R22) |
| `backend/document/review/validation.py` | 생성 | 개수·길이·금액 상한, ID와 특약 번호 검사 (E7, E9, E19) |
| `backend/document/review/sanitize.py` | 생성 | 검토용 재마스킹과 이름·주소 비우기 (R8) |
| `backend/document/review/phrases.py` | 생성 | 추가 문구 정제와 특약에서 가리기 (R24) |
| `backend/document/review/pending.py` | 생성 | 보류 계산 (R9) |
| `backend/document/review/candidates.py` | 생성 | 마스킹 후보의 합치기와 검증 (R23) |
| `backend/document/review/preview.py` | 생성 | 미리보기, 승인의 서명과 검증 (R11, R14) |
| `backend/document/review/service.py` | 생성 | R7의 순서, `review`, `prepare_analysis` (R7, R25) |
| `backend/main.py` | 수정 | 라우터 등록 |
| `.env.example` | 생성 | 변수 이름만: `POSTGRES_*` 5개, `HMAC_SECRET_KEY` |

의존 방향은 `router → service·extraction → 나머지 규칙 모듈 → schemas·tokens`다. 규칙 모듈끼리는 `preview`가 `candidates`를 쓰는 것 외에 서로 import하지 않는다. `document/review`는 `analysis`를 import하고 `analysis`의 기존 모듈은 `document/masking`과 `document/schemas`만 쓰므로 순환 참조가 없다.

**화면**

| 경로 | 구분 | 역할 |
|---|---|---|
| `frontend/__init__.py` | 생성 | 빈 파일 |
| `frontend/server.py` | 생성 | 실행 파일. 업로드를 메모리에만 두는 설정, 만료된 세션 삭제 |
| `frontend/app.py` | 생성 | 화면 순서와 면책 문구 |
| `frontend/api.py` | 생성 | `/extract`, `/review` 호출과 오류 변환 (E12) |
| `frontend/state.py` | 생성 | 세션의 검증된 값, 미검증 표시, 승인, 삭제, 분석 가능 여부 |
| `frontend/edit.py` | 생성 | 값 수정과 확인 해제, 항목 추가·삭제, ID와 특약 번호 (R18, R19) |
| `frontend/upload_view.py` | 생성 | 업로드, 문서별 상태, 재업로드 |
| `frontend/fields_view.py` | 생성 | 검토용 텍스트와 필드의 표시·입력 |
| `frontend/approval_view.py` | 생성 | 추가 문구, 미리보기, 승인 |
| `.streamlit/config.toml` | 생성 | 파일당 10MB, 세션 만료 120초, 오류 상세 숨김, 사용 통계 끄기 |

`edit.py`는 `dict`를 받아 바꾼 `dict`를 돌려주는 순수 함수만 둔다. 화면은 백엔드 모델을 import할 수 없으므로 응답 JSON을 그대로 다룬다.

**테스트와 설정**

| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/tests/conftest.py` | 생성 | 테스트용 `HMAC_SECRET_KEY`를 import 전에 설정 |
| `backend/tests/core/test_config.py`, `test_body.py` | 생성 | 키와 본문 한도 |
| `backend/tests/document/review_samples.py` | 생성 | 두 문서의 가상 PDF와 요청을 만드는 헬퍼. `contract_samples`, `registry_samples`, `make_pdf`를 재사용 |
| `backend/tests/document/test_extract_api.py` | 생성 | `/extract` |
| `backend/tests/document/test_identity.py` | 생성 | 신원 비교 |
| `backend/tests/document/test_review_api.py` | 생성 | `/review`의 검증, 마스킹, 보류 |
| `backend/tests/document/test_review_preview.py` | 생성 | 후보, 추가 문구, 미리보기, 승인 |
| `backend/tests/document/test_review_security.py` | 생성 | 위변조, 우회, 유출 |
| `backend/tests/integration/test_doc03_flow.py` | 생성 | 화면과 실제 백엔드 연결 |
| `frontend/tests/samples.py`, `test_*.py` | 생성 | 화면 테스트와 가짜 응답 |
| `frontend/tests/test_server.py` | 생성 | 메모리 업로드, 세션 정리 |
| `pyproject.toml`, `uv.lock` | 수정 | 패키지, `testpaths`에 `frontend/tests` 추가 |
| `docs/development.md` | 수정 | 8장에 화면 실행 명령 한 줄 추가 |

## 3. 기술 결정

| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 화면 서버 | `frontend/server.py`에서 공개 클래스 `st.App`의 `lifespan`으로 30초마다 만료 세션을 지움. `uv run python -m frontend.server`로 실행 | 만료 기준 120초와 합쳐 5분 안에 끝난다. 기본 동작은 다음 접속 때까지 삭제를 미룬다 | 사용자 답변 |
| 세션 삭제의 내부 속성 | 세션 저장소에는 공개된 접근 방법이 없어 내부 속성을 씀. `streamlit>=1.69,<1.70`으로 고정 | 버전을 올릴 때 AC30으로 다시 확인한다 | 사용자 답변 |
| 분석 버튼 | 두지 않고 `state.py`의 `can_analyze()`만 제공 | `/analyze`는 RPT-01의 범위다 | 사용자 답변 |
| 화면의 업로드 저장 | `server.py`에서 Starlette `MultiPartParser.spool_max_size`를 파일 한도보다 크게 설정 | Streamlit 1.69의 업로드도 같은 파서를 써 1MB를 넘으면 디스크에 쓴다(소스로 확인) | 가정 |
| 백엔드의 업로드 | `MultiPartParser`를 상속해 `spool_max_size`를 100MB로 두고, 받은 크기를 세는 스트림을 직접 넣음 | 3MB 파일로 시험해 디스크에 쓰지 않음을 확인했다. FastAPI의 `UploadFile` 인자는 한도를 바꿀 수 없다 | 가정 |
| JSON 본문 | 의존성이 본문을 한도까지 읽고 모델로 검증. 오류는 기존 `RequestValidationError`로 바꿈 | 본문을 읽는 중에 거부할 수 있고 `/analyze`가 그대로 쓴다. OpenAPI 문서에는 본문 형식이 자동으로 나오지 않는다 | 가정 |
| 모듈 위치 | `document/review/` 하위 패키지 | 책임이 10개라 한 파일이면 500줄을 넘는다. 기능 ID가 DOC이다 | 가정 |
| 토큰 형식 | `만료시각.서명`. 서명 대상은 용도, 만료 시각, 키를 정렬한 JSON | 표준 라이브러리만 쓴다. 시각은 `tokens.py`의 함수 하나로 읽어 테스트에서 바꾼다 | 가정 |
| 승인할 때 값의 비교 | 처리 전후의 `contract`, `registry`, `extra_phrases`를 모델끼리 비교 | R14의 '바뀌는 값이 없다'를 항목마다 나열하지 않아도 된다 | 가정 |
| 재마스킹 비용 | 한 요청 안에서 같은 문자열은 한 번만 마스킹 | `source_text`가 여러 필드에 반복된다. 요청이 끝나면 버린다 | 가정 |
| 무효가 된 비교 결과의 이름 | 현재 임대인 이름으로 다시 만듦 | 서명이 없는 문자열을 그대로 돌려주지 않는다 | 가정 |
| 예상하지 못한 오류 | 라우터에서 잡아 고정 문구만 기록하고 `AppException`으로 바꿈 | 기본 동작은 예외 메시지를 콘솔에 남겨 문서 내용이 나갈 수 있다 | 가정 |
| 입력 칸 초기화 | 위젯 키에 회차를 붙이고 응답·취소·문서 교체 때 올림 | 이전 키의 값이 세션에서 사라져 R26을 지킨다. 수정할 때마다 입력 칸의 포커스가 풀린다 | 가정 |
| 원본 파일 삭제 | 업로드 칸을 새로 만들고 업로드 저장소에서도 파일을 지움 | 칸만 바꾸면 파일이 세션이 끝날 때까지 남을 수 있다 | 가정 |
| 백엔드 주소 | `api.py`의 상수 `http://127.0.0.1:8000` | 배포 설정은 이번 범위가 아니다 | 가정 |

**새 패키지**
- `streamlit>=1.69,<1.70`: 화면(ziplens.md 기술 스택). 현재 잠금 버전인 numpy 2.3.5, pillow 13.0.0, protobuf 7.37.1, pandas 3.1.2, starlette 1.11.2와 요구 범위가 맞는다. pyarrow, altair 등이 함께 설치된다.
- `httpx`: 화면의 API 호출. 이미 설치되어 있으며(0.29.0) 직접 쓰므로 의존성에 적는다.

**사용자가 할 일**: T1이 끝나면 `HMAC_SECRET_KEY`가 없는 환경에서는 서버와 `alembic`이 시작되지 않는다. `.env`에 직접 한 줄을 추가해야 한다. 값은 `python -c "import secrets; print(secrets.token_hex(32))"`로 만든다.

## 4. 작업 목록

테스트 이름은 `test_doc03_ac번호_동작` 형식이다. 아래에는 파일과 AC만 적는다.

### 4.1 백엔드
- [x] **T1** 서명 키 검사 (AC34)
  - 테스트: `backend/tests/core/test_config.py`
  - 구현: `config.py`의 `SecretStr`과 검사, 오류에 입력값 숨김, `conftest.py`, `.env.example` (R22, E18)
- [x] **T2** (준비) 모델과 서명
  - 테스트: `test_review_security.py`에 용도·내용·만료 시각을 바꾼 토큰이 거부되는지 확인
  - 구현: `schemas.py`, `tokens.py` (R22)
- [x] **T3** 신원 비교 (AC6, AC7)
  - 테스트: `test_identity.py`
  - 구현: `identity.py`의 비교 (R3)
- [x] **T4** 메모리에서만 받는 업로드와 100MB 한도 (AC5)
  - 테스트: `test_extract_api.py`. 디스크로 옮기는 동작이 불리면 실패하게 하고, `Content-Length`가 없는 요청도 보낸다
  - 구현: `body.py`의 한도 읽기, `router.py`의 업로드 파서 (R2, E2)
- [x] **T5** 두 문서의 추출과 응답 (AC1, AC2, AC31)
  - 테스트: `test_extract_api.py`
  - 구현: `extraction.py`, `candidates.py`의 첫 후보, `main.py` 등록 (R1, R3, R4, R23, E6)
- [x] **T6** 문서별 실패와 전체 실패 (AC3, AC4)
  - 테스트: `test_extract_api.py`
  - 구현: `extraction.py`의 실패 처리. 전체 실패는 먼저 실패한 예외의 클래스로 다시 raise (R1, E1, E3, E4, E5)
- [x] **T7** 입력 검증과 상한 (AC22, AC43, AC48)
  - 테스트: `test_review_api.py`, `backend/tests/core/test_body.py`. 분석 준비 함수 쪽은 T16에서 추가
  - 구현: `validation.py`, `body.py`의 JSON 의존성, `service.py`의 `review` 뼈대, 빈 소유자 목록 처리 (R2, R7, R9, E7, E8, E9, E13, E19)
- [x] **T8** 검토용 재마스킹 (AC11, AC12, AC13)
  - 테스트: `test_review_api.py`
  - 구현: `sanitize.py` (R7, R8)
- [x] **T9** 보류 계산 (AC14, AC15, AC16)
  - 테스트: `test_review_api.py`
  - 구현: `pending.py` (R9)
- [x] **T10** 신원 비교 결과의 무효화 (AC9, AC10, AC33)
  - 테스트: `test_identity.py`
  - 구현: `identity.py`의 재검증 (R5, R6, R22)
- [x] **T11** 외부 전송 미리보기 (AC18, AC19)
  - 테스트: `test_review_preview.py`
  - 구현: `preview.py`의 마스킹과 특약 나누기. `mask_for_external` 재사용 (R11, E10, E11)
- [x] **T12** 마스킹 후보의 누적과 검증 (AC36, AC37, AC38)
  - 테스트: `test_review_preview.py`
  - 구현: `candidates.py`의 합치기, 서명 검증, 상한 (R23, E14, E17)
- [x] **T13** 추가 문구 정제 (AC40, AC41, AC46)
  - 테스트: `test_review_preview.py`
  - 구현: `masking.py`의 공개 함수, `phrases.py`의 정제·치환·재확인, `removal_failed` (R24, E16)
- [x] **T14** 분석 준비와 승인 (AC17, AC20, AC21)
  - 테스트: `test_review_preview.py`
  - 구현: `preview.py`의 승인 검증, `service.py`의 `prepare_analysis`와 차단 사유 순서 (R10, R12, R14, R25, E15)

### 4.2 보안 검증
앞 작업의 코드를 공격하는 입력으로 확인하고, 실패하면 해당 모듈을 고친다. 테스트는 모두 `test_review_security.py`에 둔다.
- [x] **T15** 위변조와 재사용 (AC32, AC39, AC38의 분석 준비 함수)
  - 확인: 신원 비교·후보·승인 토큰의 변조와 만료 경계, 마스킹 결과가 같은 값 변경 (R13, R14, R22, R23)
- [x] **T16** `/review` 우회 (AC42, AC47, AC22·AC43·AC46의 분석 준비 함수)
  - 확인: 분석 준비 함수가 같은 검증을 다시 실행하는지, 시험용 엔드포인트의 2MB 제한 (R7, R24, R25)
- [x] **T17** 번호 폐기 (AC8, AC35)
  - 확인: 메모리에 식별 객체가 남지 않는지, 서명 함수에 전달된 값과 토큰에 번호가 없는지 (R4, R22, E5, E6)
- [x] **T18** 로그·파일·DB에 남기지 않음 (AC23)
  - 구현: `router.py`의 예상하지 못한 오류 처리. 예외 메시지에 문서 내용을 넣어 확인 (R20)

### 4.3 화면
`streamlit.testing.v1.AppTest`를 쓰고 `api.py`의 호출은 가짜로 바꾼다. 1.69에는 업로드 칸의 테스트 기능이 있다.
- [x] **T19** (준비) 실행 파일과 설정
  - 테스트: `frontend/tests/test_server.py`에 1MB를 넘는 업로드가 디스크를 쓰지 않는지, 화면 오류가 나도 입력값이 콘솔에 나오지 않는지 확인
  - 구현: 패키지 설치, `server.py`, `config.toml`, `api.py`, `state.py`, `app.py` (R15, R20)
- [x] **T20** 업로드와 문서별 재추출 (AC24)
  - 테스트: `frontend/tests/test_upload.py`
  - 구현: `upload_view.py`, 문서 결합과 원본 삭제 (R6, R16, R20, E3)
- [x] **T21** 값과 근거의 표시 (AC26)
  - 테스트: `frontend/tests/test_fields.py`
  - 구현: `fields_view.py` (R17, R19)
- [x] **T22** 수정, 추가, 삭제 (AC27)
  - 테스트: `frontend/tests/test_edit.py`
  - 구현: `edit.py`, `fields_view.py`의 입력. 종류마다 지금까지 쓴 가장 큰 번호를 세션에 보관 (R18, R19)
- [x] **T23** 미리보기와 승인 (AC25)
  - 테스트: `frontend/tests/test_approval.py`
  - 구현: `approval_view.py`, 변경 때 승인 삭제와 `/review` 재호출 (R12, R13, R24의 안내)
- [x] **T24** 미검증 입력과 연결 실패 (AC29, AC44, AC45)
  - 테스트: `frontend/tests/test_unverified.py`. `backend`를 import하지 않는지도 확인
  - 구현: `state.py`의 미검증 표시, 입력 취소, `can_analyze()`, 재시도 (R15, R26, E12)
- [x] **T25** 모두 지우기 (AC28)
  - 테스트: `frontend/tests/test_clear.py`
  - 구현: `state.py`의 삭제 (R20, R21)

### 4.4 통합 테스트
- [x] **T26** 화면과 실제 백엔드의 연결 (AC1, AC20, AC25를 이어서 확인)
  - 테스트: `backend/tests/integration/test_doc03_flow.py`. 가상 PDF 업로드 → 보증금 수정 → 확인 → 승인 → 분석 준비 함수가 승인한 특약을 돌려주는지 확인. 가짜 응답과 실제 응답의 형식이 달라지는 것을 찾는다. OCR·LLM·DB를 쓰지 않아 기본 실행에 포함한다
  - 구현: `api.py`의 HTTP 연결만 FastAPI `TestClient`로 바꾼다
- [x] **T27** 연결이 끊긴 세션의 정리 (AC30)
  - 테스트: `frontend/tests/test_server.py`, `@pytest.mark.integration`. 실제 화면 서버를 띄워 파일을 올리고 연결을 끊은 뒤, 다른 접속 없이 5분 안에 세션과 파일이 없어지는지 확인
  - 구현: `server.py`의 삭제 작업. 지킬 수 없으면 구현을 멈추고 명세를 먼저 고친다 (R21)
- [ ] **T28** 마무리
  - 실제 브라우저로 업로드부터 승인까지 한 번 확인하고, `development.md` 8장에 실행 명령을 추가한다
  - `feature.md` 기능 목록의 DOC-03을 `[x]`로 바꾼다

- [x] **T29** (대조) 화면의 명세 차이 수정 (AC26)
  - 근거 문장의 거주지 주소 숨김, 목록·특약의 낮은 신뢰도 표시, 추출 실패 때 승인 삭제, 재추출 때 이전 미리보기 삭제 (R13, R17, E12)
- [x] **T30** (대조) 만료된 세션의 내용 비우기 (AC30)
  - Streamlit 반복문이 마지막 세션 객체를 붙들어 `server.py`에서 내용을 직접 비운다 (R21)

## 5. 검증 명령어
- 백엔드: `uv run pytest backend/tests/document backend/tests/core -k doc03`
- 보안 검증: `uv run pytest backend/tests/document/test_review_security.py`
- 화면: `uv run pytest frontend/tests`
- 통합: `uv run pytest backend/tests/integration`, `uv run pytest -m integration frontend/tests/test_server.py`
- 작업별: `uv run pytest -k "doc03_ac12_"`처럼 해당 AC 번호로 실행
- 직접 실행: `uv run fastapi dev backend/main.py`, `uv run python -m frontend.server`
- 전체 완료 조건: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
