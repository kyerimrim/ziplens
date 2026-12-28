# ANL-03 문서 대조 규칙 구현 계획

> 상태: 승인 | 명세: [ANL-03.md](../specs/ANL-03.md) | 수정일: 2026-12-28

## 1. 접근 방법
`check_documents`는 `now`를 분석일로 바꾸고, `pending_fields`를 경로로 찾는 표로 만든 뒤 규칙 함수를 R1의 순서로 불러 Signal을 잇는다. 규칙 함수는 모두 순수 함수이고 서로의 결과를 읽지 않는다. 상태와 사유 문구는 `reason_code`별 표 한 곳에서 정하며, 규칙은 코드와 근거만 고른다. 주소는 문자열을 요소로 나누는 일과 두 주소를 비교해 판정하는 일을 나눈다. 입력은 DOC-03의 `AnalysisInput`을 그대로 쓰고, 테스트의 보류 목록은 DOC-03의 `pending.compute`로 만든다. 선행 기능의 코드는 고치지 않는다.

## 2. 파일 구조
| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/core/signals.py` | 생성 | ANL-04와 함께 쓰는 `SignalStatus`, `Signal`, `SignalEvidence` |
| `backend/analysis/schemas.py` | 수정 | `DocumentCheckResult` 추가 |
| `backend/analysis/check/__init__.py` | 생성 | `check_documents` 공개 |
| `backend/analysis/check/checker.py` | 생성 | `check_documents`. 분석일, 문서 없음, 규칙 순서, 발급일 규칙 (R1, R3, R20, R21) |
| `backend/analysis/check/common.py` | 생성 | `reason_code`별 상태·문구 표, 보류 조회, 근거와 Signal 만들기 (R2, R4) |
| `backend/analysis/check/address.py` | 생성 | 주소 문자열을 요소로 나누기. 문자열만 받고 모델을 모른다 (R6, R7, R8의 체계 식별) |
| `backend/analysis/check/address_rule.py` | 생성 | 건물 종류, 요소 비교, `ADDRESS` 판정 (R8~R11) |
| `backend/analysis/check/people.py` | 생성 | `OWNER`, `IDENTITY`. 동명이인 판단을 함께 쓴다 (R12~R16) |
| `backend/analysis/check/rights.py` | 생성 | 권리 3종 (R17~R19) |
| `backend/tests/analysis/check_samples.py` | 생성 | 명세 7장의 기준 문서와 값을 바꾸는 헬퍼 |
| `backend/tests/analysis/test_check_address.py` | 생성 | 주소 |
| `backend/tests/analysis/test_check_people.py` | 생성 | 임대인·소유자, 신원 비교 |
| `backend/tests/analysis/test_check_rights.py` | 생성 | 권리 |
| `backend/tests/analysis/test_check_documents.py` | 생성 | 발급일, 규칙의 독립, 문서 없음, 문구, 비노출 |
| `backend/tests/analysis/test_check_labels.py` | 생성 | 라벨을 붙인 가상 문서 쌍 (AC2) |
| `docs/feature.md` | 수정 | 완료 뒤 기능 목록의 체크박스 |

의존 방향은 `checker → address_rule·people·rights → common → core/signals`, `address_rule → address`다. 규칙 모듈끼리는 import하지 않는다. `analysis/check`는 `document/review/schemas`를 import하고, 그 모듈은 `analysis/schemas`만 쓰므로 순환 참조가 없다. 구현 파일은 모두 250줄 이내로 예상한다.

## 3. 기술 결정
| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 공통 모델의 위치 | Signal 관련 3개만 `core/`, `DocumentCheckResult`는 `analysis/schemas.py` | `development.md` 3장의 구조를 따른다. 결과 모델은 분석 도메인의 출력이다 | 가정 |
| 주소의 공백 | 먼저 지우지 않고, 요소를 나눈 뒤 요소 안에서만 지움 | 먼저 지우면 `가상로 12 202호`가 `12202호`가 된다 | 가정 |
| 붙여 쓴 지역명 | 번지 앞의 글에서 공백을 뺀 것이 서로 같으면 지역 요소는 모두 같다고 봄. 다를 때만 요소를 나누어 불일치와 누락을 구분 | `분당구구미동`처럼 경계가 모호한 글을 잘못 나누어 불일치로 알리지 않는다. 글자가 모두 같을 때만 적용하므로 유사도 판정이 아니다 | 가정 |
| 시·도 약칭 | 글의 맨 앞에서만 바꿈. `부산진구`, `제주시`, `광주시`는 시·도로 보지 않음 | 시·군·구 이름이 약칭과 겹친다. `광주시`는 경기도에도 있어 시·도 누락으로 둔다 | 가정 |
| 번지와 호수의 구별 | 번지 뒤에 `동`·`층`·`호`가 오면 번지로 보지 않음. `을지로3가`의 `로3`은 도로명으로 보지 않음 | `가동 202호`를 둘째 지번으로, 지번주소를 도로명으로 읽지 않는다 | 가정 |
| 도로명 계약서와 등기부 `property_address` | 동·층·호를 비교하는 데 쓰므로 R11의 2번과 4번을 항상 적용 | R8의 문장대로다. 등기부의 소재지번이 둘 이상이면 도로명끼리 같아도 보류한다 | 가정 |
| 호수가 여럿인 주소 | 동·층·호마다 찾은 값 전체를 묶어 비교 | `201호, 202호`와 `202호`를 같다고 하지 않는다 | 가정 |
| 이름이 미확인인 동명이인 소유자 | 임대인의 `NAME_AMBIGUOUS`와 별도로 `FIELD_UNCONFIRMED`를 냄 | R15는 이름이 확인된 소유자만 생략한다. 확인할 항목이 가려지지 않는다 | 가정 |
| `evidence`에 담는 사람 | 자기 이름이 보류면 자기 이름만, 그 밖의 `OWNER`는 자기 이름과 상대 문서의 모든 이름 | 비교에 쓴 값을 모두 보여 준다 | 가정 |
| `evidence`의 `value` 표기 | 금액은 숫자 문자열, 날짜는 `YYYY-MM-DD`, 참·거짓은 `true`·`false`, 상태는 `RightStatus`의 값. 목록은 `None`이고 원문과 `confirmed`만 담음. 문서가 없으면 빈 목록 | 명세의 타입이 `str`이고 표시는 RPT-01이 맡는다 | 가정 |
| 사유의 덧붙임 | 표의 문구 뒤에 정해진 문장만 이음(빠진 권리, 일부 말소, 일부 미확인, 재열람 안내) | 값이 문구에 섞일 길이 없다 (R4) | 가정 |
| 법인 표기 | NFKC로 `㈜`를 `(주)`로 바꾼 뒤 `주식회사`도 `(주)`로 통일 | 표준 라이브러리로 충분하다 | 가정 |

**새 패키지**: 없음

**알려진 한계**
- `비01호`와 `B1호`처럼 앞의 0이 다르면 다른 호로 본다. R7이 정한 표기 차이가 아니다.
- `가상빌라가동`처럼 건물 이름에 붙은 한글 동은 읽지 않는다. 집합건물에서 한쪽만 이렇게 쓰면 `UNIT_MISSING`으로 보류된다.
- 모두 가상 문서로만 검증한다. 실제 발급본의 부동산 표시와 주소 표기는 따로 확인해야 한다.

## 4. 작업 목록
테스트 이름은 `test_anl03_ac번호_동작` 형식이다. 아래에는 파일과 AC만 적는다.

### 4.1 공통과 발급일
- [x] **T1** (준비) 모델, 기준 문서, 공통 함수
  - 테스트: `test_check_documents.py`에 모델의 검증 오류가 입력값을 담지 않는지 확인 (AC22의 일부)
  - 구현: `core/signals.py`, `analysis/schemas.py`, `check/common.py`, `check_samples.py` (R2, R4, R5)
- [x] **T2** 분석일과 발급일 (AC16, AC17)
  - 테스트: `test_check_documents.py`
  - 구현: `checker.py`의 `check_documents` 뼈대와 발급일 규칙 (R20, R21, E5, E6)

### 4.2 권리
- [x] **T3** 권리와 목록의 판정 (AC12, AC13, AC14)
  - 테스트: `test_check_rights.py`. 세 목록에 같은 경우를 반복한다
  - 구현: `rights.py` (R17, R18, E4)
- [x] **T4** 확인된 정보와 미확인 정보의 구분 (AC15, AC27)
  - 테스트: `test_check_rights.py`
  - 구현: `rights.py`의 근거와 덧붙이는 문장 (R17, R19)

### 4.3 주소
- [x] **T5** 지번주소의 표기 통일과 비교 (AC3, AC4)
  - 테스트: `test_check_address.py`. `부산진구`, `제주시`, `을지로3가`, `가동 202호`와 붙여 쓴 주소를 함께 확인
  - 구현: `address.py`, `address_rule.py`의 요소 비교. AC4의 도로명은 T7에서 통과 (R6, R7, R9)
- [x] **T6** 건물 종류와 동·층·호 (AC6, AC23, AC24)
  - 테스트: `test_check_address.py`
  - 구현: `address_rule.py`의 건물 종류와 누락 판단 (R10, E7)
- [x] **T7** 도로명주소와 비교할 수 없는 주소 (AC5, AC7, AC25, AC4의 도로명)
  - 테스트: `test_check_address.py`. 도로명 계약서와 소재지번이 둘인 등기부도 확인
  - 구현: `address.py`의 도로명과 체계 식별, `address_rule.py`의 판정 순서 (R8, R11, E3)

### 4.4 사람
- [x] **T8** 임대인과 소유자 (AC8, AC9, AC10)
  - 테스트: `test_check_people.py`. 이름이 미확인인 동명이인 소유자의 Signal도 확인
  - 구현: `people.py`의 이름 통일, 동명이인, `OWNER` (R12~R15, E2)
- [x] **T9** 신원 비교 (AC11, AC26)
  - 테스트: `test_check_people.py`. AC26은 `identity.compare`로 서명한 결과와 `prepare_analysis`를 실제로 거친다
  - 구현: `people.py`의 `IDENTITY` (R16, E2)

### 4.5 전체
- [x] **T10** 정상 문서와 문서 없음 (AC1, AC19)
  - 테스트: `test_check_documents.py`
  - 구현: `checker.py`의 규칙 순서와 `DOCUMENT_MISSING` (R1, R3, E1)
- [x] **T11** 규칙의 독립과 보류 범위 (AC18, AC20)
  - 테스트: `test_check_documents.py`
  - 구현: 실패하면 해당 규칙을 고친다 (R1, R2)
- [x] **T12** 문구와 비노출 (AC21, AC22)
  - 테스트: `test_check_documents.py`. 표의 모든 `reason_code`가 실제로 나왔는지 집합으로 비교한다
  - 구현: 실패하면 `common.py`의 문구나 해당 규칙을 고친다 (R4, R5)
- [x] **T13** 라벨을 붙인 문서 쌍 (AC2)
  - 테스트: `test_check_labels.py`. `realtor_form_pages`와 `registry_lines`의 줄을 바꿔 AC2가 정한 11가지를 만들고, `structure_contract` → `structure_registry` → `identity.compare` → 모두 확인 → `prepare_analysis` → `check_documents`를 실행한다. 라벨은 손으로 적는다
  - 구현: 실패하면 해당 규칙을 고친다. 선행 기능의 문제면 멈추고 알린다 (R1~R21)
- [x] **T14** 마무리
  - 전체 완료 조건을 확인하고 `feature.md` 기능 목록의 ANL-03을 `[x]`로 바꾼다

## 5. 검증 명령어
- 기능 전체: `uv run pytest backend/tests/analysis -k anl03`
- 주소: `uv run pytest backend/tests/analysis/test_check_address.py`
- 사람: `uv run pytest backend/tests/analysis/test_check_people.py`
- 권리: `uv run pytest backend/tests/analysis/test_check_rights.py`
- 발급일과 전체: `uv run pytest backend/tests/analysis/test_check_documents.py`
- 라벨: `uv run pytest backend/tests/analysis/test_check_labels.py`
- 작업별: `uv run pytest -k "anl03_ac12_"`처럼 해당 AC 번호로 실행
- 전체 완료 조건: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
