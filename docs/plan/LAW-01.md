# LAW-01 법령 조문 검색 구현 계획

> 진행: 기능 구현 완료·성능 검증 미완료 (T15, T16은 추후)
>
> 상태: 승인 | 명세: [LAW-01.md](../specs/LAW-01.md) | 수정일: 2026-12-28

## 1. 접근 방법
먼저 R23의 네 가지를 확인하고 기록한다. 통과하면 `수집 명령 → 수집본(JSON) → 적재 명령 → PostgreSQL → 검색 함수` 순서로 만든다. 검색은 질문을 임베딩한 뒤 읽기 전용 트랜잭션 하나에서 자료 상태 확인, 직접 조회, 유사도 계산을 하고, 임계값과 정렬은 `service.py`가 적용한다. 그래서 규칙 대부분을 DB 없이 시험할 수 있다. 마지막에 평가로 임계값을 정하고 검증한다. `backend/core`의 `Settings`, `engine`, 예외 클래스와 OCR의 지연 로딩 방식을 재사용한다.

## 2. 파일 구조

**기능**

| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/core/config.py` | 수정 | `LAW_TOP_K`, `LAW_MIN_SIMILARITY`, `LAW_API_OC`와 범위 검사 |
| `backend/law/__init__.py` | 생성 | 빈 파일 |
| `backend/law/schemas.py` | 생성 | 명세 3·4장의 모델 |
| `backend/law/statutes.py` | 생성 | 수집 대상 3종의 정의와 순서, 법령명 정규화, 조문번호 해석·표기, 출처 URL |
| `backend/law/references.py` | 생성 | 질문에서 법령명과 조문번호 찾기 (R14) |
| `backend/law/snapshot.py` | 생성 | 수집본의 모델, 검증, 원자적 교체, 읽기 (R4) |
| `backend/law/collector.py` | 생성 | Open API 호출, 응답 해석, 수집 명령 (R1~R3, R5) |
| `backend/law/embedding.py` | 생성 | `EmbeddingModel`, bge-m3 구현, 벡터 검사, 모델 받기 명령 (R10~R13) |
| `backend/law/repository.py` | 생성 | 테이블 정의, 같은 시점의 읽기, 자료 전체 교체 (R8, R9) |
| `backend/law/loader.py` | 생성 | 달라진 조문 계산, 임베딩, 적재 명령 (R6, R7) |
| `backend/law/service.py` | 생성 | `search_laws`, `find_article`, `get_law_statuses` (R14~R17, R24) |
| `backend/law/data/statutes.json` | 생성 | 수집본. 커밋한다 |
| `backend/alembic/env.py` | 수정 | `core/session.py`의 `database_url`과 `repository.py`의 메타데이터 사용. 테스트용 URL을 넘길 수 있게 함 |
| `backend/alembic/versions/…_create_law_tables.py` | 생성 | `vector` 확장, `laws`, `law_articles` |

**평가**

| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/law/evaluation/__init__.py` | 생성 | 빈 파일 |
| `backend/law/evaluation/questions.json` | 생성 | 평가 질문 60개 |
| `backend/law/evaluation/dataset.py` | 생성 | 질문 읽기와 검사 (R18, E11) |
| `backend/law/evaluation/metrics.py` | 생성 | 지표, 임계값 선정, 실패 분류. 순수 함수 (R18, R19, R22) |
| `backend/law/evaluation/keyword.py` | 생성 | 글자 2개 단위 BM25 (R21) |
| `backend/law/evaluation/run.py` | 생성 | `tune`(설정용), `validate`(검증용) 명령 |
| `backend/law/evaluation/quantize.py` | 생성 | FP32에서 INT8 모델을 만드는 명령 (R21) |
| `backend/law/evaluation/benchmark.py` | 생성 | 읽기·추론 시간, 프로세스와 전체 시스템의 최대 메모리 측정 (R21) |
| `docs/eval/LAW-01.md` | 생성 | 사전 검증과 평가 결과 (R22, R23) |

**테스트와 설정**

| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/tests/law/fakes.py` | 생성 | 가짜 모델, 가짜 저장소, 작은 수집본 |
| `backend/tests/law/test_collector.py`, `test_loader.py`, `test_embedding.py`, `test_search.py`, `test_find_article.py`, `test_evaluation.py`, `test_eval_record.py` | 생성 | 기본 테스트 |
| `backend/tests/law/conftest.py`, `test_law_db.py`, `test_law_model.py` | 생성 | 임시 데이터베이스와 `integration` 테스트 |
| `backend/tests/core/test_config.py` | 수정 | 새 설정의 범위 |
| `pyproject.toml`, `uv.lock` | 수정 | 새 패키지 |
| `docs/development.md` | 수정 | 8장에 마이그레이션, 모델 받기, 수집, 적재, 평가 명령 추가 |

의존 방향은 `service·loader → repository·embedding·references·snapshot → statutes·schemas`다. `collector`는 `snapshot`과 `statutes`만 쓴다. `evaluation`은 `law`를 쓰지만 반대는 없다. 500줄을 넘을 것으로 보이는 파일은 없다.

## 3. 기술 결정

| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 배포 메모리 | EC2 사양은 정하지 않음. 전체 시스템 4GB 이하는 최적화 목표이며 완료 기준이 아님 | 측정 결과와 검색 성능을 보고 배포 단계에서 모델과 사양을 정한다 | 사용자 답변 |
| 전체 메모리 측정 | FastAPI 프로세스에서 OCR과 임베딩을 동시에 실행하고, PostgreSQL 컨테이너와 화면 서버를 합한 값을 0.2초마다 재서 최댓값을 기록. FP32와 INT8 각각 측정 | 항목별 최댓값을 더하면 실제보다 커진다. 임베딩을 쓰는 API가 아직 없어 측정용 프로세스가 `backend.main`의 앱과 두 모델을 함께 띄운다. Windows에서 잰 값이라 EC2와 다를 수 있다 | 사용자 답변 / 가정 |
| 사전 검증 코드 | 스크래치 폴더의 일회용 스크립트. 커밋하지 않음 | R23 전에는 기능 코드를 쓰지 않는다. 결과와 방법은 `docs/eval/LAW-01.md`에 남긴다 | 가정 |
| 모델 파일 | `BAAI/bge-m3` 리비전 `5617a9f61b028005a4858fdac845db406aefb181`의 `onnx/`를 `models/weights/bge-m3/`에 받음 | 이미 `.gitignore`에 있는 경로다 | 가정 |
| 토큰화와 추론 | `tokenizers`로 글 하나씩 처리하고 CLS 벡터를 정규화. 자르기는 끔 | 패딩이 필요 없고 배치 구성에 따라 결과가 달라지지 않는다. 출력 이름과 CLS 위치는 T1에서 확인한다 | 가정 |
| 모델 지연 로딩 | 모델 객체 안에서 `Lock`으로 한 번만 읽고, 성공했을 때만 보관 | OCR의 `@cache`는 동시에 처음 호출하면 두 번 읽을 수 있다 | 가정 |
| 테이블 | `laws`(법령명, 시행일, 수집일, 출처)와 `law_articles`(조문, 벡터, 모델 ID, 차원). 조문번호는 조와 가지번호를 정수로 저장 | 제3조의2를 제3조와 제4조 사이에 정렬한다 | 가정 |
| 적재 | 기존 벡터를 읽어 필요한 것만 임베딩한 뒤, 트랜잭션 하나에서 모두 지우고 다시 넣음 | 100행 안팎이라 행별 갱신보다 단순하고, 이전 자료가 섞이지 않는다 | 가정 |
| 적재 결과의 '변경' | 기존 조문 중 다시 임베딩한 조문 | 모델을 바꾼 경우도 셀 수 있다 | 가정 |
| 검색의 같은 시점 | 질문을 먼저 임베딩한 뒤 `REPEATABLE READ` 읽기 전용 트랜잭션을 염 | 추론하는 동안 DB 연결을 잡아 두지 않는다. 유사도 계산 전에 모델 ID와 차원을 확인한다 | 가정 |
| 함수의 인자 | 호출하는 기능은 요청만 넘김. 테스트는 `monkeypatch`로 모델과 저장소를 바꿈 | LAW-02, ANL-04, LAW-03이 DB 세션을 몰라도 된다 | 가정 |
| 질문의 낫표 | `「민법」 제618조`도 직접 조회 | 법령명과 조문번호가 함께 있으므로 R14에 해당한다 | 가정 |
| 민법의 E6 검사 | 제618~654조에만 적용 | 수집하지 않는 조문 때문에 실패하지 않게 한다 | 가정 |
| 인증값 보호 | `SecretStr`, 리디렉션 금지, `httpx` 로그 끄기, 오류는 종류만 출력 | `httpx`는 요청 URL을 INFO 로그에 남긴다 | 가정 |
| 임계값의 임시 기본값 | T14까지 `1.0` | 정하지 않은 값으로 조문이 나오지 않는다. AC20이 바뀌었는지 확인한다 | 가정 |
| 평가의 순위 계산 | `tune`은 수집본과 벡터를 메모리에서 비교, `validate`는 `search_laws`와 실제 DB 사용 | INT8을 비교할 때 DB를 바꾸지 않는다. 완료 기준은 실제 검색 경로로 잰다 | 가정 |
| 통합 테스트의 DB | 이름이 임의인 임시 데이터베이스를 만들고 마이그레이션한 뒤, 끝나면 그 데이터베이스만 지움 | 개발용 자료를 건드리지 않고 여러 연결의 커밋을 시험한다 | 가정 |

**새 패키지** (모두 설치 없이 의존성 해석만 확인함)
- `tokenizers`(1.0.1): bge-m3의 토큰화. onnxruntime만으로는 글을 토큰으로 바꿀 수 없다. 추가로 설치되는 패키지는 없다.
- `huggingface-hub`(2.8.0): 모델 받기. PaddleOCR과 함께 이미 설치되어 있으며 직접 쓰므로 의존성에 적는다.
- `psutil`(7.2.2, dev): 메모리 측정. 이미 설치되어 있으며 직접 쓰므로 적는다.
- `onnx`(1.24.0)와 `ml-dtypes`(0.7.0): INT8 변환에만 필요하다. 프로젝트에 추가하지 않고 `uv run --with onnx`로 한 번만 쓴다.

**내려받는 파일**: 모델 약 2.3GB와 INT8 변환 결과. C 드라이브의 남은 공간은 약 40GB다.

**사용자가 할 일**
- T1에서 Open API가 승인이나 IP 문제로 거부되면 신청 상태를 확인한다. `LAW_API_OC`는 이미 `.env`에 있다.
- T13에서 평가 질문 60개의 정답 조문을 확인한다. 확인을 받기 전에는 측정하지 않는다.

## 4. 작업 목록

테스트 이름은 `test_law01_ac번호_동작` 형식이다. 아래에는 파일과 AC만 적는다.

### 4.1 사전 검증
- [x] **T1** 네 가지 전제 확인 (AC26)
  - 테스트: `test_eval_record.py`. 네 항목마다 날짜, 환경, 측정값, 통과 여부가 있는지 확인
  - 구현: 새 패키지와 모델을 받고, Open API 응답 구조, 출처 URL, ONNX CPU 추론, PaddleOCR 동시 실행을 확인해 `docs/eval/LAW-01.md`에 기록. FP32의 전체 시스템 메모리도 잼. 인증값이 든 응답이나 URL은 남기지 않음 (R23, E12)
  - **통과하지 못하면 멈추고 사용자에게 묻는다. 기록하기 전에는 T2로 넘어가지 않는다.**

### 4.2 수집과 적재
- [x] **T2** (준비) 설정, 모델, 법령 정의
  - 테스트: `test_config.py`에 세 설정의 경계값
  - 구현: `config.py`, `schemas.py`, `statutes.py`
- [x] **T3** API 응답을 수집본으로 변환 (AC1)
  - 테스트: `test_collector.py`. T1에서 확인한 구조의 가상 응답 사용
  - 구현: `collector.py`의 해석, `snapshot.py`의 모델 (R1, R2, R3)
- [x] **T4** 수집본의 검증과 원자적 교체, 인증값 보호 (AC2, AC3)
  - 테스트: `test_collector.py`
  - 구현: `snapshot.py`의 검증과 `os.replace`, `collector.py`의 호출과 명령 (R1, R4, R5, E5, E6)
  - 통과하면 실제로 수집해 `statutes.json`을 만들고 원문과 표본을 대조
- [x] **T5** 임베딩 모델 (AC6, AC7, AC18)
  - 테스트: `test_embedding.py`, `test_law_model.py`(AC18). AC6과 AC7의 검색 경로는 T8에서 추가
  - 구현: `embedding.py` (R10, R11, R12, R13, E3, E7, E9)
- [x] **T6** 적재와 달라진 조문만 임베딩 (AC4, AC23의 적재)
  - 테스트: `test_loader.py`
  - 구현: `loader.py` (R6, R7, R9, E8, E9)
- [x] **T7** 실제 DB의 저장과 롤백 (AC16)
  - 테스트: `test_law_db.py`, `conftest.py`의 임시 데이터베이스
  - 구현: 마이그레이션, `env.py`, `repository.py` (R8, R9, R13, E7, E8)

### 4.3 검색
- [x] **T8** 임베딩 검색과 임계값 (AC11, AC12, AC13)
  - 테스트: `test_search.py`. AC6과 AC7의 검색 경로 포함
  - 구현: `service.py`의 `search_laws` (R11, R12, R16, E1, E3)
- [x] **T9** 조문번호 직접 조회와 전환 (AC8, AC9, AC10)
  - 테스트: `test_search.py`
  - 구현: `references.py`, `service.py`의 결합 (R14, R15)
- [x] **T10** 모델 혼용 방지, 실패, 질문 비노출 (AC5, AC14, AC23의 검색)
  - 테스트: `test_search.py`
  - 구현: `service.py`의 상태 확인과 예외 변환 (R9, R13, R17, E2, E3, E4, E9)
- [x] **T11** 정확한 조문 조회 (AC21, AC22)
  - 테스트: `test_find_article.py`
  - 구현: `service.py`의 `find_article` (R17, R24, E2, E4, E10)
- [x] **T12** 상태 조회와 같은 시점의 검색 (AC17, AC25)
  - 테스트: `test_law_db.py`
  - 구현: `get_law_statuses`, `repository.py`의 읽기 (R1, R6, R8, E4)

### 4.4 평가
- [x] **T13** 평가 데이터와 지표 (AC15, AC24)
  - 테스트: `test_evaluation.py`
  - 구현: `dataset.py`, `metrics.py`, `keyword.py`, `questions.json` 초안 (R18, R19, R21, E11)
  - **정답 조문을 사용자에게 확인받아 고정한 뒤 T14로 넘어간다.**
- [x] **T14** 임계값 선정과 FP32·INT8 비교 (AC20의 일부)
  - 테스트: `test_eval_record.py`에 적힌 임계값과 설정 기본값이 같은지 추가
  - 구현: `run.py`의 `tune`, `quantize.py`, `benchmark.py`. 설정용 질문만 사용. 검색 지표, 모델 크기, 시간, 프로세스와 전체 시스템의 메모리를 기록하고 임계값을 `config.py`에 반영 (R18, R21, R22)
- [ ] **T15** 검증용 질문의 완료 기준과 기록 (AC19, AC20)
  - 테스트: `test_law_model.py`(AC19), `test_eval_record.py`(AC20)
  - 구현: `run.py`의 `validate`, 키워드 검색 비교, 실패 사례 분류와 원인 기록 (R19, R20, R21, R22)
  - **미달이면 임계값을 고치지 않는다. 완료로 표시하지 않고 원인과 개선 방안을 보고한다.**
- [ ] **T16** (마무리) 문서와 완료 표시
  - `development.md` 8장에 명령 추가. 전체 완료 조건을 통과하면 `feature.md`의 LAW-01을 `[x]`로 바꿈
- [x] **T17** (대조) 평가 명령의 실행 경로 테스트 (AC15)
  - `test_evaluation.py`: 가짜 모델·저장소로 `run tune`, `run validate`

## 5. 검증 명령어

모델을 받고 마이그레이션, 수집, 적재를 마친 뒤 평가한다.

```
uv run python -m backend.law.embedding                       # 모델 받기
uv run alembic -c backend/alembic.ini upgrade head           # 테이블 만들기
uv run python -m backend.law.collector                       # 수집본 갱신
uv run python -m backend.law.loader                          # 적재
uv run --with onnx python -m backend.law.evaluation.quantize # INT8 만들기
uv run python -m backend.law.evaluation.run tune
uv run python -m backend.law.evaluation.benchmark
uv run python -m backend.law.evaluation.run validate
```

작업별 테스트:

```
uv run pytest backend/tests/law/test_collector.py            # 다른 파일도 같은 방식
uv run pytest -m integration backend/tests/law               # 실제 모델·DB
```

전체 완료 조건: 아래가 모두 통과하고, 검증용 질문이 R19의 완료 기준을 만족한다.

```
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run pytest -m integration backend/tests/law
```
