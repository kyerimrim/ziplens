# ANL-04 특약 위험 신호 점검 구현 계획

> 상태: 승인 | 명세: [ANL-04.md](../specs/ANL-04.md) | 수정일: 2026-12-29

## 1. 접근 방법
`check_terms`는 목록의 상태를 확인하고, 외부 호출이 없는 규칙 점검을 모든 특약에 먼저 끝낸다. 그다음 스레드 풀에서 규칙의 근거 조문 조회와 특약별 LLM 판정을 실행하고, 전체 제한 시간까지만 기다린다. 특약 하나의 판정은 `search_laws` → 강행규정 `find_article` → `LLMClient` → `verify_citations` → 설명 검사 순서이며, 단계마다 남은 시간을 먼저 확인한다. 마지막에 메인 스레드가 끝난 결과만 모아 R14의 조정을 하고 `Signal`을 만든다. LAW-01, LAW-02, DOC-02, DOC-03의 코드는 고치지 않고 공개 함수만 쓴다.

재사용: `law.service.search_laws`·`find_article`, `law.citations.verify_citations`, `law.citation_text.find_text_issues`·`paragraph_numbers`, `law.statutes`의 이름·번호 해석, `document.masking.mask_for_external`, `document.review.candidates.current_values`, 테스트의 `check_samples.py`.

## 2. 파일 구조
| 경로 | 구분 | 역할 |
|---|---|---|
| `pyproject.toml`, `uv.lock` | 수정 | `anthropic` 추가 |
| `backend/core/config.py`, `.env.example` | 수정 | 명세 3장의 설정 8개. 키는 `SecretStr` |
| `backend/core/signals.py` | 수정 | `Signal`에 `articles`, `explanation` |
| `backend/analysis/schemas.py` | 수정 | `TermCheckResult`, `LlmTrace`, `LlmTermJudgement` |
| `backend/llm/__init__.py` | 생성 | `get_client()`. `LLM_PROVIDER`로 구현을 고른다 (R17) |
| `backend/llm/client.py` | 생성 | `LLMClient`(Protocol), `LlmReply`, 스키마 만들기와 출력 해석. 제공자를 모른다 |
| `backend/llm/claude.py`, `groq.py` | 생성 | HTTP 요청 1회와 응답 분류 (R9, R17, E5~E7) |
| `backend/analysis/terms/__init__.py` | 생성 | `check_terms` 공개 |
| `backend/analysis/terms/checker.py` | 생성 | 목록 상태, 스레드 풀, 결과 모으기, 신호 순서, 최종 상태 (R1~R3, R7, R14, R15, R20) |
| `backend/analysis/terms/common.py` | 생성 | 코드별 상태·문구 표, `Signal` 만들기 (R4) |
| `backend/analysis/terms/rules.py` | 생성 | 규칙 8개의 정규식과 근거 조문 표. 문자열만 받는다 (R5) |
| `backend/analysis/terms/budget.py` | 생성 | 시계, 남은 시간, 429 대기, 점검 한 번 동안의 조문 보관 (R9, R10, R20) |
| `backend/analysis/terms/prompt.py` | 생성 | 고정 지시문과 입력 JSON (R8, R11) |
| `backend/analysis/terms/judge.py` | 생성 | 특약 하나의 판정과 재시도 (R9, R10, R13) |
| `backend/analysis/terms/explanation.py` | 생성 | 섞인 인용, 금지어, 개인정보, 특약 문장 검사 (R12, R19) |
| `backend/analysis/terms/evaluation/` | 생성 | `terms.json`(특약 40개), `dataset.py`(읽기·검사), `metrics.py`(세 측정), `run.py`(실행) (R18) |
| `backend/tests/llm/test_clients.py` | 생성 | 두 구현의 요청 횟수, 분류, 비노출 |
| `backend/tests/analysis/terms_samples.py` | 생성 | 입력, 가짜 `LLMClient`, 가짜 법령, 가짜 시계 |
| `backend/tests/analysis/test_terms_rules.py` | 생성 | 규칙과 라벨 자료 |
| `backend/tests/analysis/test_terms_check.py` | 생성 | 목록 상태, 신호, 최종 상태, 재점검 |
| `backend/tests/analysis/test_terms_judge.py` | 생성 | 근거 조문, 출력, 인용, 설명 |
| `backend/tests/analysis/test_terms_limits.py` | 생성 | 개수, 길이, 재시도, 시간 |
| `backend/tests/analysis/test_terms_safety.py` | 생성 | 전송 범위와 비노출 |
| `backend/tests/analysis/test_terms_evaluation.py` | 생성 | 측정 계산, 평가 자료, 기록 |
| `backend/tests/integration/test_anl04_llm.py` | 생성 | 실제 연동 (AC20) |
| `docs/eval/ANL-04.md` | 생성 | 연동과 평가 기록 |
| `docs/development.md`, `docs/feature.md` | 수정 | 평가 명령 추가, 기능 목록의 체크박스 |

의존 방향은 `checker → judge → explanation·prompt·budget`, `checker → rules·common`, `judge → llm·law`, `explanation → law·document`다. `llm/`은 `core/`만 알고 `analysis`를 모른다. `core/signals → law/schemas`가 새로 생기지만 `law/schemas`는 다른 모듈을 import하지 않아 순환이 없다. 구현 파일은 모두 250줄 이내로 예상한다.

## 3. 기술 결정
| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| Claude 호출 | 공식 SDK `anthropic`의 `AsyncAnthropic`, `max_retries=0`, `messages.create` | 오류 분류와 버전 관리를 SDK에 맡긴다. `parse()`의 검증 오류에는 출력이 담길 수 있어 쓰지 않는다 | 가정 |
| 실제 호출의 제공자 | T17~T19는 Groq만. Claude 구현은 T4의 가짜 서버로만 확인 | 개발 중에 비용을 쓰지 않는다. Claude의 실제 확인은 배포 전 필수 조건이다 | 사용자 답변 |
| Groq 호출 | 이미 있는 `httpx`로 `/openai/v1/chat/completions` 요청 | 요청 한 종류뿐이라 패키지를 늘리지 않는다 | 가정 |
| 실패의 전달 | 예외 대신 `LlmReply(output, failure, retry_after, usage)`를 돌려줌. `failure`는 `retryable`, `rejected`, `invalid_output` | 명세 6장이 새 예외 클래스를 막는다. 원래 예외에 담긴 본문이 퍼지지 않는다 | 가정 |
| 재시도의 위치 | 구현은 요청 1회만, 재시도는 `judge.py` | 429 대기를 특약끼리 나누고 전체 시간과 맞춘다 | 가정 |
| 호출 한 번의 시간 | 작업 스레드에서 `asyncio.run(asyncio.wait_for(...))` | SDK와 `httpx`의 `timeout`은 단계별이라 전체 시간을 보장하지 않는다. 취소하면 연결도 닫힌다 | 가정 |
| 동시 처리 | `ThreadPoolExecutor`. 특약용 스레드는 설정값만큼, 규칙의 조문 조회는 별도 1개 | `search_laws`가 동기 함수다. 조문 조회가 특약의 자리를 빼앗지 않는다 | 가정 |
| 제한 시간 뒤 | 끝난 결과만 읽고 `shutdown(wait=False, cancel_futures=True)`. 작업 스레드도 단계마다 남은 시간을 확인 | 늦은 작업이 다음 단계로 가지 않고 돌려준 결과도 바뀌지 않는다 | 가정 |
| 시계와 `LLMClient`의 주입 | 공개 함수는 `check_terms(data)`. 안쪽 `run(data, client, clock)`을 테스트와 평가가 씀 | 공개 인터페이스를 바꾸지 않고 가짜 시계와 측정용 클라이언트를 넣는다 | 가정 |
| 출력의 길이 제한 | JSON 스키마가 아닌 `field_validator`에서 검사 | Claude는 문자열 길이를 강제하지 않는다. 두 제공자에 같은 스키마를 보낸다 | 가정 |
| JSON 스키마 | Pydantic 스키마의 모든 객체에 `additionalProperties: false`를 넣는 함수 하나 | 두 제공자의 strict 모드 조건이다. `Citation`(LAW-02)을 고치지 않는다 | 가정 |
| 섞인 인용의 의존 판단 | `find_text_issues`를 검증된 조문을 바꿔 가며 호출. 빈 목록으로 부르면 조문이 적혔는지, 구절이 틀린 조문을 뺀 목록으로 부르면 3번 조건을 알 수 있다 | 조문 표기를 찾는 코드를 다시 만들지 않는다. DB도 다시 읽지 않는다 | 가정 |
| 규칙의 근거 조문 | 걸린 규칙 전체에서 겹치지 않는 조문만 한 번씩 조회 | `find_article`은 호출마다 법령 전체를 읽는다 | 가정 |
| `LawArticle`의 위치 | `law/schemas.py`에 두고 `core/signals.py`가 import | 옮기면 법령 기능의 코드를 고쳐야 한다 | 가정 |
| SDK 로그 | `anthropic`, `httpx`, `httpx2`, `httpcore`의 로거를 `WARNING`으로 고정 | 로그 수준이 `DEBUG`이면 SDK가 요청 본문을 남긴다 (R16) | 가정 |
| 추론 강도와 출력 상한 | Claude `effort: medium`, Groq `reasoning_effort: medium`, 출력 8,000토큰 | 조정용 특약으로 확인한 뒤 고정한다 | 가정 |
| 평가의 중간 결과 | `outputs/anl04/`(Git 제외)에 특약 ID, 상태, 개수, 시간, 토큰만 저장하고 끝난 특약은 건너뜀 | Groq의 하루 한도 때문에 나누어 실행한다. 특약은 모두 가상이고 글은 저장하지 않는다 | 가정 |

**새 패키지**: `anthropic` (2026-12-29 최신 2.25.0, Python 3.10 이상). 배포 기본인 Claude Haiku 5.5를 호출한다. 함께 필요한 `httpx2`, `pydantic`, `anyio`는 이미 설치되어 있고, `docstring-parser`, `jiter`, `opentelemetry-api`, `sniffio`, `truststore`(Windows) 중 없는 것이 추가된다.

**알려진 한계**
- 배포 전 확인을 마칠 때까지 Claude의 실제 JSON 출력, 인용 검증, 성능은 확인되지 않은 상태다. 지시문도 Groq에 맞춰져 있다.
- 규칙은 정해진 표현만 찾는다. 돌려 쓴 표현은 LLM에 의존한다.
- 멈출 수 없는 DB 조회나 임베딩이 남아 있으면 서버 종료가 그만큼 늦어질 수 있다.
- Groq의 `usage` 필드 이름은 공식 문서에서 확인하지 못했다. T18의 첫 실제 응답으로 확인하고 다르면 고친다.

## 4. 작업 목록
테스트 이름은 `test_anl04_ac번호_동작` 형식이다. 아래에는 파일과 AC만 적는다.

### 4.1 모델과 규칙
- [x] **T1** (준비) 모델과 설정 (AC22, AC9의 설정)
  - 테스트: `test_terms_check.py`에서 두 필드의 기본값, `test_config.py`에서 설정의 경계값과 범위 밖 값. ANL-03의 기존 테스트를 그대로 실행한다
  - 구현: `signals.py`, `analysis/schemas.py`, `config.py`, `.env.example` (명세 3장, 4장)
- [x] **T2** 규칙 8개 (AC3, AC4, AC5)
  - 테스트: `test_terms_rules.py`. 라벨을 먼저 적고 구현한다. 20,000자를 반복한 입력이 1초 안에 끝나는지도 확인한다
  - 구현: `rules.py`의 문장 나누기, 부정 표현, 비율, 규칙 표 (R5)
- [x] **T3** 목록의 상태, 규칙 신호, 전송 차단 (AC2, AC6, AC7)
  - 테스트: `test_terms_check.py`
  - 구현: `common.py`, `budget.py`의 조문 보관, `checker.py`의 뼈대 (R1~R4, R6, R7, E1, E2)

### 4.2 LLM 판정
- [x] **T4** LLM 어댑터 (AC10의 HTTP 요청 횟수, AC19의 제공자 선택)
  - 테스트: `test_clients.py`. 로컬 가짜 HTTP 서버로 두 구현에 같은 경우(정상, 지연, 연결 끊김, 401, 429, 500, 거부, 잘림, 잘못된 JSON, 키 없음)를 반복한다
  - 구현: `uv add anthropic`, `backend/llm/` (R9, R11, R16, R17, E5~E7)
- [x] **T5** 특약 하나의 정상 판정과 전송 범위 (AC1, AC8)
  - 테스트: `test_terms_check.py`, `test_terms_safety.py`
  - 구현: `prompt.py`, `judge.py`, `checker.py`의 스레드 풀 (R8, R11, R13)
- [x] **T6** 근거 조문과 잘못된 출력 (AC12, AC13)
  - 테스트: `test_terms_judge.py`
  - 구현: `judge.py`의 근거 조문 구성과 출력 처리 (R10, R11, R13, E3, E4, E7)
- [x] **T7** 인용 검증 (AC14, AC15, AC25)
  - 테스트: `test_terms_judge.py`. `verify_citations`는 실제로 실행하고 `find_article`만 가짜로 둔다
  - 구현: `judge.py`의 검증 단계, `explanation.py`의 섞인 인용과 금지어 (R12, E8)
- [x] **T8** 프롬프트 인젝션과 설명 속 개인정보 (AC24, AC27)
  - 테스트: `test_terms_safety.py`. 29자와 30자 경계를 함께 확인한다
  - 구현: `explanation.py` (R19, E11)

### 4.3 한도와 시간
- [x] **T9** 개수, 길이, 빈 특약, 동시 처리 (AC9, AC26)
  - 테스트: `test_terms_limits.py`
  - 구현: `checker.py`, `judge.py` (R7, R9, E10)
- [x] **T10** 재시도와 429 대기 (AC10, AC29)
  - 테스트: `test_terms_limits.py`. 가짜 시계와 동시 처리 1개로 순서를 고정한다
  - 구현: `judge.py`의 재시도, `budget.py`의 대기 (R9, E5, E6)
- [x] **T11** 전체 제한 시간 (AC11, AC28)
  - 테스트: `test_terms_limits.py`. AC11은 가짜 시계, AC28은 실제 시간 1초로 확인한다
  - 구현: `budget.py`의 남은 시간, `checker.py`의 마감 처리 (R20, E9)

### 4.4 최종 상태와 보안
- [x] **T12** 최종 상태와 판정 단계 (AC16, AC17)
  - 테스트: `test_terms_check.py`
  - 구현: `checker.py`의 R14 조정과 서버 전용 필드 (R3, R14)
- [x] **T13** 고친 특약의 재점검 (AC18)
  - 테스트: `test_terms_check.py`. DOC-03의 `prepare_analysis`를 실제로 거친다
  - 구현: 실패하면 해당 부분을 고친다 (R15)
- [x] **T14** 문구와 비노출 (AC19)
  - 테스트: `test_terms_safety.py`. 로그 수준을 `DEBUG`로 두고 가짜 HTTP 서버와 두 구현을 실제로 거친다. 나온 `reason_code` 집합을 명세 4장의 표와 비교한다
  - 구현: 실패하면 `common.py`의 문구나 로거 설정을 고친다 (R4, R16)

### 4.5 평가와 실제 연동
- [x] **T15** 측정 계산 (AC23)
  - 테스트: `test_terms_evaluation.py`
  - 구현: `evaluation/metrics.py` (R18)
- [x] **T16** 평가 실행기 (AC21의 자료 검사)
  - 테스트: `test_terms_evaluation.py`에서 개수, 라벨의 짝, 겹침, LAW-01 질문과의 겹침을 확인하고, 가짜 클라이언트로 중단한 뒤 이어서 실행한다
  - 구현: `evaluation/dataset.py`, `run.py`(`tune`·`final`, 호출 간격, 시간·토큰 기록) (R18)
- [x] **T17** 평가 특약과 지시문 (AC21의 일부)
  - 특약 40개와 라벨을 만들고 **사용자의 확인을 받아 고정한다.** 그 뒤 Groq와 조정용 20개로만 지시문을 다듬는다. `GROQ_API_KEY`가 필요하다
  - 구현: `terms.json`, `prompt.py` (R11, R18)
- [x] **T18** 실제 연동 (AC20)
  - 먼저 DB 마이그레이션, 법령 적재, 기본 검색 동작을 확인한다
  - 테스트: `test_anl04_llm.py`(`integration`). Groq로 실행하며 한도에 걸리지 않게 `TERM_LLM_CONCURRENCY=1`로 둔다. 키가 없으면 건너뛰며 통과로 세지 않는다
  - 구현: Groq로 통과한 날짜와 모델 ID를 `docs/eval/ANL-04.md`에 적는다 (R10~R12, R17)
- [ ] **T19** 최종 측정과 기록 (AC21)
  - 규칙, 지시문, 모델을 고정한 뒤 Groq를 최종 측정용으로 측정한다. 하루 한도 때문에 여러 날 걸릴 수 있다
  - 테스트: `test_terms_evaluation.py`에서 기록에 R18의 항목이 모두 있는지 확인한다
  - 구현: `docs/eval/ANL-04.md`. '배포 전 확인'에 Claude의 연동 확인(3회)과 최종 측정(20회)을 미완료로 적는다 (R18)
- [ ] **T20** 마무리
  - `development.md` 8장에 평가 명령을 더하고, 전체 완료 조건을 확인한 뒤 `feature.md` 기능 목록의 ANL-04를 `[x]`로 바꾼다
- [x] **T21** (대조) AC19를 T14의 계획대로 보강
  - 테스트: `test_terms_leak.py`. 두 구현과 가짜 HTTP 서버를 거쳐 4장의 모든 `reason_code`를 낸다

T17의 조정, T18, T19를 마치지 못하면 ANL-04는 미완료로 남긴다.

## 5. 검증 명령어
- 기능 전체: `uv run pytest -k anl04`
- 규칙: `uv run pytest backend/tests/analysis/test_terms_rules.py`
- 목록과 최종 상태: `uv run pytest backend/tests/analysis/test_terms_check.py`
- LLM 판정: `uv run pytest backend/tests/analysis/test_terms_judge.py backend/tests/llm`
- 한도와 시간: `uv run pytest backend/tests/analysis/test_terms_limits.py`
- 비노출: `uv run pytest backend/tests/analysis/test_terms_safety.py`
- 평가 계산과 기록: `uv run pytest backend/tests/analysis/test_terms_evaluation.py`
- 작업별: `uv run pytest -k "anl04_ac12_"`처럼 해당 AC 번호로 실행
- 실제 연동: `uv run pytest -m integration backend/tests/integration/test_anl04_llm.py`
- 평가: `uv run python -m backend.analysis.terms.evaluation.run tune`, 고정한 뒤 `final`. 제공자는 `LLM_PROVIDER`로 고른다
- 전체 완료 조건: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
