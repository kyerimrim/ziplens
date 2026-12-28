# LAW-02 인용 검증 구현 계획

> 상태: 승인 | 명세: [LAW-02.md](../specs/LAW-02.md) | 수정일: 2026-12-28

## 1. 접근 방법
`verify_citations`는 `상한 검사 → 인용 판정 → 본문 검증` 순서로 실행한다. 인용은 `(법령명, 조, 가지번호)`를 키로 근거와 비교하고, 근거에 있는 조문만 LAW-01의 `find_article`로 한 번씩 조회한다. 검증된 조문의 키와 실제 항 번호만 본문 검증에 넘긴다. 본문 검증은 DB를 모르는 순수 함수이며, 정리한 사본을 앞에서부터 한 번 읽으면서 조문·항과 그 출처를 판정한다. `normalize_law_name`, `parse_article_number`, `find_article`은 그대로 재사용하고 LAW-01의 코드는 고치지 않는다.

## 2. 파일 구조
| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/law/schemas.py` | 수정 | 명세 3·4장의 모델 추가 |
| `backend/law/citations.py` | 생성 | `verify_citations`. 상한 검사, 인용 판정, 구절 대조 (R1~R4, R12, R13) |
| `backend/law/citation_text.py` | 생성 | `find_text_issues`. 본문 정리와 표기 판정, 원문의 항 번호 읽기 (R5~R11, R15) |
| `backend/tests/law/test_citations.py` | 생성 | 인용 목록, 상한, 실패, 비노출, 수집본 전체 |
| `backend/tests/law/test_citation_text.py` | 생성 | 본문 규칙과 처리 시간 |
| `backend/tests/law/conftest.py` | 수정 | 수집본을 가짜 모델로 적재한 가짜 저장소 fixture |
| `backend/tests/law/test_law_db.py` | 수정 | AC15 `integration` 테스트 추가 |

의존 방향은 `citations → citation_text → statutes·schemas`, `citations → service`다. 반대 방향의 import는 없다. 두 구현 파일은 각각 200줄 이내로 예상한다. 인용 판정은 DB 조회가 필요하고 본문 판정은 정규식 위주라 책임이 달라 나눈다.

## 3. 기술 결정
| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 본문 정규식 | `references.py`를 공유하지 않고 새로 작성 | 명세 8장에 적은 대로 LAW-01의 규칙은 번호를 일부만 읽고 느려질 수 있다. 법령명은 `statutes.LAWS`에서 만들어 목록이 달라지지 않게 한다 | 가정 |
| 읽는 방식 | `(법령명 또는 계약 표시)? + 조문 또는 항`을 찾은 뒤, 이어진 항·호·목과 연결어를 반복해서 읽음 | 연결된 조문마다 출처를 유지하고, 다른 말이 나오면 바로 끝난다 (R6, R7) | 가정 |
| 숫자 읽기 | 소유 수량자(`++`)와 앞 글자 검사로 덩어리의 첫 글자에서만 시작 | Python 3.12의 `re`로 충분하고 되돌아가며 다시 읽지 않는다 (R15) | 가정 |
| 수집 대상 밖의 근거 | `normalize_law_name`이나 `parse_article_number`가 `None`이면 비교하지 않고 `NOT_IN_EVIDENCE` | `None`끼리 같다고 보면 다른 법령의 인용이 통과한다 | 가정 |
| 구절의 제목 제거 | DB 조문의 `article_number`와 `title`로 만든 머리말을 원문과 같은 방법으로 정리해 앞에서 뺌 | 제목 안에 괄호가 있어도 정확하다. 수집본 112개에서 확인했다 | 가정 |
| `제3조 ①` | 띄어 써도 `제3조①`과 같이 `UNKNOWN_SOURCE` | NFKC로 바꾸면 `제3조 1`이 되어 없는 항이 통과한다. 조문 표기는 띄어쓰기를 무시한다 (R5) | 가정 |
| `제` 없는 항·호 | 조문이나 항에 이어질 때만 인식. 따로 적힌 `2항`은 보지 않음 | `민법 제623조 9항`은 막고 `3항목` 같은 일반 표현은 버리지 않는다 | 가정 |
| 금액 판별 | 앞에 법령명이나 계약 표시가 없고 `제`도 없는 `N조`에만 적용. `원칙`, `원상` 등은 `원`으로 보지 않음 | `민법 3조 원칙`이 금액으로 빠져나가지 않는다 | 가정 |
| 테스트 자료 | 커밋된 `statutes.json`을 가짜 모델로 적재 | 실제 항, 한자, 개정 표시를 그대로 쓰며 자료를 따로 만들지 않는다 | 가정 |

**새 패키지**: 없음

**알려진 한계**
- `find_article`은 호출할 때마다 전체 자료를 읽는다. 근거가 20개까지이므로 한 요청에 최대 20번이다. LAW-01을 고치지 않고 T11에서 시간을 확인한다.
- `민법(제623조)`, `민법 제623조(임대인의 의무) 제1항`처럼 괄호가 끼면 출처를 잇지 못해 본문을 쓰지 않는다. `2인 1조`도 조문으로 본다. 모두 안전한 쪽의 오류이며, ANL-04와 LAW-03에서 본문이 버려지는 비율을 잴 때 함께 본다.

## 4. 작업 목록
테스트 이름은 `test_law02_ac번호_동작` 형식이다. 아래에는 파일과 AC만 적는다.

### 4.1 인용 목록
- [x] **T1** 입출력 모델과 입력값 비노출 (AC22)
  - 테스트: `test_citations.py`
  - 구현: `schemas.py`에 모델 추가. 입력 모델 둘에 `hide_input_in_errors=True` (R13)
- [x] **T2** 형식, 근거, DB 조회 순서의 판정 (AC1, AC2, AC3, AC4)
  - 테스트: `test_citations.py`, `conftest.py`의 fixture
  - 구현: `citations.py`의 `verify_citations`와 조문별 조회 보관 (R1, R2, R4, R12, E2)
- [x] **T3** 구절 대조 (AC5, AC6)
  - 테스트: `test_citations.py`
  - 구현: `citations.py`의 표기 정리와 비교 (R3)
- [x] **T4** 근거 버전과 입력 상한 (AC16의 인용 목록, AC20)
  - 테스트: `test_citations.py`. 근거가 두 번 있고 하나만 다른 경우 포함
  - 구현: `citations.py`의 시행일·원문 비교와 맨 앞의 상한 검사 (R2, E5)

### 4.2 본문
- [x] **T5** 법령명이 적힌 조문과 연결 (AC7, AC8, AC16의 본문)
  - 테스트: `test_citation_text.py`. AC8과 AC16은 `verify_citations`로 확인
  - 구현: `citation_text.py`의 본문 정리, 법령명·조문 읽기, 연결어, 금액 제외. `citations.py`에 연결 (R5, R6, E3)
- [x] **T6** 다른 법령, 계약 조항, 출처 불명 (AC9, AC17, AC19)
  - 테스트: `test_citation_text.py`. AC17의 인용 목록은 `test_citations.py`
  - 구현: `citation_text.py`의 앞 글자·수식어 검사와 계약 표시 (R6, R7, R8)
- [x] **T7** 잘못된 번호와 전각·보이지 않는 문자 (AC18)
  - 테스트: `test_citation_text.py`. `제3조 ①`과 `제623조 9항` 추가. 인용 목록의 조문번호는 `test_citations.py`
  - 구현: `citation_text.py`의 번호 전체 읽기 (R5)
- [x] **T8** 항, 호·목, 판례 (AC10, AC11)
  - 테스트: `test_citation_text.py`
  - 구현: `citation_text.py`의 항 번호 읽기, 호·목과 사건번호, 결과 순서 (R5, R9, R10, R11)

### 4.3 전체 확인
- [x] **T9** 실패 전달, 호출 횟수, 비노출 (AC12, AC13)
  - 테스트: `test_citations.py`. 로그, 예외 메시지, 결과의 JSON에서 표식 문자열을 찾음
  - 구현: 어긋난 부분만 수정 (R12, R13, E1, E4)
- [x] **T10** 수집본 전체와 처리 시간 (AC14, AC21)
  - 테스트: `test_citations.py`(AC14, AC21의 구절), `test_citation_text.py`(AC21의 본문)
  - 구현: 어긋난 부분만 수정 (R3, R9, R15)
- [x] **T11** 실제 DB (AC15)
  - 테스트: `test_law_db.py`. 기존 임시 데이터베이스 fixture 사용
  - 구현: 없음. 근거 20개의 처리 시간도 한 번 재서 보고 (R2, R4)
- [x] **T12** (마무리) 완료 표시
  - 전체 완료 조건을 통과하면 이 목록과 `feature.md`의 LAW-02를 `[x]`로 바꿈

### 4.4 대조
- [x] **T13** (대조) 연결어 뒤의 금액을 조문으로 읽지 않음 (AC7)
  - 테스트: `test_citation_text.py`
  - 구현: `citation_text.py` (R5)

R14는 ANL-04와 LAW-03에서 구현하고 확인한다.

## 5. 검증 명령어
작업별 테스트:

```
uv run pytest backend/tests/law/test_citations.py
uv run pytest backend/tests/law/test_citation_text.py
uv run pytest -m integration backend/tests/law/test_law_db.py   # PostgreSQL 필요
```

전체 완료 조건:

```
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run pytest -m integration backend/tests/law/test_law_db.py
```
