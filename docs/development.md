# ZipLens 개발 지침서

> 행동 지침: [CLAUDE.md](../CLAUDE.md) | 기획: [ziplens.md](./ziplens.md) | 기능 명세: [feature.md](./feature.md) | 작성일: 2026-12-22

## 1. 적용 범위

- `backend/`와 `frontend/`의 모든 코드에 적용한다.
- 기능이 **무엇을** 하는지는 `feature.md`와 `specs/{ID}.md`를 따르고, 코드를 **어떻게** 작성하는지는 이 문서를 따른다.

## 2. 스택

- 언어·환경: Python 3.12, uv
- 백엔드: FastAPI, Pydantic
- 화면: Streamlit
- 저장소: PostgreSQL + pgvector
- 품질: pytest, Ruff

문서 처리와 AI를 포함한 전체 목록은 [ziplens.md 4장](./ziplens.md#4-기술-스택)에 있다. 버전은 `pyproject.toml`과 `uv.lock`을 기준으로 한다. 목록에 있는 패키지라도 해당 기능을 구현할 때 허락을 받고 설치한다.

## 3. 패키지 구조

```
backend/
  main.py         # 앱 생성, 라우터 등록만
  core/           # 설정, DB 세션, 공통 응답·예외, 공통 모델(SignalStatus, Signal 등)
  llm/            # LLMClient
  document/       # DOC
  analysis/       # ANL
  law/            # LAW
  report/         # RPT
  alembic/        # DB 마이그레이션
  tests/          # 도메인별 하위 폴더
frontend/         # Streamlit
docs/specs/       # 기능별 상세 명세
```

- 폴더와 파일은 해당 기능을 구현할 때 만든다.
- 도메인 폴더는 `router.py`(HTTP 입출력), `service.py`(로직), `schemas.py`(Pydantic 모델)를 기본으로 하고, 필요한 파일만 만든다.
- 둘 이상의 도메인이 쓰는 모델만 `core/`에 둔다.
- `frontend/`는 백엔드 코드를 import하지 않고 HTTP API로만 호출한다.

### 3.1 모듈 및 파일 분리 원칙

- 단일 책임 원칙(SRP)을 기준으로 모듈을 구성한다.
- 구현 파일은 가급적 500줄 이내로 유지한다.
- 500줄을 초과하는 경우 책임, 응집도, 의존 관계를 검토하여 분리 여부를 판단한다.
- 여러 독립적인 책임을 가진 기능은 하위 패키지로 분리할 수 있다.
- 공통 로직은 실제 공유 필요성이 있을 때만 별도 모듈로 분리한다.
- 정규표현식과 상수는 관련 로직을 담당하는 모듈에 배치한다.
- 모듈 간 순환 참조와 중복 구현을 방지한다.
- 줄 수 제한을 맞추기 위한 불필요한 파일 분리 및 코드 압축을 지양한다.
- 리팩터링 시 기존 동작, 공개 인터페이스 및 보안 정책을 유지한다.

## 4. 코드 스타일

- Ruff 기본 규칙과 import 정렬을 따른다.
- 함수 인자와 반환값에 타입 힌트를 쓴다.
- import는 `backend.`으로 시작하는 절대 경로로 쓴다.
- 도메인 간 데이터는 `dict`가 아닌 Pydantic 모델로 전달한다.
- router에 비즈니스 로직을 넣지 않는다.
- 성공 응답은 `ApiResponse[T]`로 반환하고, 에러는 `AppException` 하위 클래스를 raise한다.
- 식별자는 영어, docstring과 주석은 한국어로 쓴다.

## 5. 개발 방식 (SDD)

규칙의 원본은 [feature.md 0장](./feature.md#0-구현-규칙-auto-mode-포함)이다. 기능마다 다음 순서로 진행한다.

1. 상세 명세 `docs/specs/{ID}.md`를 작성한다. (1~2: `/spec-specify`)
2. 사용자 확인을 받는다.
3. 구현 계획 `docs/plan/{ID}.md`를 작성하고 사용자 확인을 받는다. (`/spec-plan`)
4. 수용 기준(AC)을 테스트로 작성한다. (4~7: `/spec-implement`)
5. 테스트가 통과하도록 구현한다.
6. [8장](#8-실행검증-명령)의 완료 조건을 확인한다.
7. `docs/plan/{ID}.md` 작업 목록과 `feature.md` 기능 목록의 체크박스를 `[x]`로 바꾼다.

코드와 명세가 다르면 명세를 먼저 고친다.

## 6. 테스트

- AC마다 테스트를 1개 이상 작성하고, 이름에 AC ID를 넣는다. 예: `test_doc01_ac1_text_pdf_skips_ocr`
- 테스트·fixture·헬퍼 함수에는 무엇을 확인하거나 준비하는지 한국어 docstring 한 줄을 쓴다.
- 테스트 본문은 `# given`, `# when`, `# then` 주석으로 단계를 나눈다. 준비 코드가 없으면 `# given`을 생략한다.
- LLM·OCR·DB는 가짜 객체로 대체한다.
- 실제 LLM·OCR·DB를 쓰는 테스트에는 `@pytest.mark.integration`을 붙인다. 기본 실행에서는 제외된다.
- 테스트 데이터는 가상 문서만 사용한다.
- 테스트 파일은 구현 파일과 반드시 1:1로 구성하지 않는다.
- 테스트 파일은 줄 수보다 검증 목적과 범위를 기준으로 분리한다.

## 7. 개인정보·보안

- 사용자의 원본 문서, 추출 텍스트, 분석 결과를 디스크나 DB에 저장하지 않는다.
- 로그와 예외 메시지에 문서 내용과 개인정보를 남기지 않는다.
- 외부 LLM 전송 범위는 [feature.md 공통 원칙](./feature.md#공통-원칙)을 따른다. Claude vision은 가상 문서에만 사용한다.
- API 키는 `.env`로만 관리하고, 필요한 변수 이름은 값 없이 `.env.example`에 적는다.

## 8. 실행·검증 명령

모든 명령은 프로젝트 루트에서 실행한다.

```
uv sync                                  # 의존성 설치
uv run fastapi dev backend/main.py       # 개발 서버
uv run python -m frontend.server         # 화면 서버
uv run ruff check .                      # lint
uv run ruff format --check .             # 포맷 확인
uv run pytest                            # 기본 테스트
uv run pytest -m integration             # 실제 연동 테스트

# 법령 검색 (LAW-01)
uv run python -m backend.law.embedding                       # 모델 받기 (약 2.3GB)
uv run alembic -c backend/alembic.ini upgrade head           # 테이블 만들기
uv run python -m backend.law.collector                       # 수집본 갱신 (LAW_API_OC 필요)
uv run python -m backend.law.loader                          # 수집본 적재
uv run --with onnx python -m backend.law.evaluation.quantize # INT8 모델 만들기
uv run python -m backend.law.evaluation.run tune             # 설정용 평가 (--int8)
uv run python -m backend.law.evaluation.benchmark            # 시간·메모리 측정
uv run python -m backend.law.evaluation.run validate         # 검증용 평가. 방식을 고정한 뒤에만 실행

# 특약 점검 평가 (ANL-04). 제공자는 LLM_PROVIDER로 고른다
uv run python -m backend.analysis.terms.evaluation.run tune   # 조정용 20개
uv run python -m backend.analysis.terms.evaluation.run final  # 규칙·지시문·모델을 고정한 뒤에만 실행
```

**완료 조건:** `ruff check`, `ruff format --check`, `pytest`가 모두 통과한다.
