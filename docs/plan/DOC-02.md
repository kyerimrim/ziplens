# DOC-02 개인정보 탐지·마스킹 구현 계획

> 상태: 승인 | 명세: [DOC-02.md](../specs/DOC-02.md) | 수정일: 2026-12-24

## 1. 접근 방법
새 파일 `backend/document/masking.py`에 `mask_for_review`와 `mask_for_external`을 둔다. 탐지 함수들이 텍스트에서 종류와 위치를 찾으면, 공통 치환 함수가 겹치지 않게 골라 치환 문구로 바꾼다. 두 용도는 같은 탐지 함수를 쓰고, 가릴 종류만 다르게 고른다. 외부 전송용은 먼저 이름과 주소가 있는지 확인하고, 치환한 뒤 재검증을 통과해야 텍스트를 반환한다. 입력은 DOC-01의 `ExtractedDocument`를, 예외는 기존 `AppException` 구조를 그대로 쓴다.

## 2. 파일 구조
| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/core/exceptions.py` | 수정 | `MaskingFailedException` |
| `backend/document/schemas.py` | 수정 | `MaskedPage`, `PiiDetection`, `MaskedDocument` |
| `backend/document/masking.py` | 생성 | 탐지, 치환, 재검증, 서비스 함수 2개 |
| `backend/tests/core/test_exception_handler.py` | 수정 | 기존 parametrize에 새 예외 추가 |
| `backend/tests/document/test_masking.py` | 생성 | AC1~AC16 |

## 3. 기술 결정
| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 번호의 경계 | 숫자와 하이픈만 이어진 번호로 보고 공백은 경계로 봄 | 나란히 있는 개인정보의 노출을 막는다. 명세 R2에 반영했다 | 사용자 답변 |
| 파일 위치 | `service.py`가 아닌 `masking.py` | `service.py`는 파일 추출을 맡고 있어 역할이 다르다 | 가정 |
| 탐지 구조 | 종류·시작·끝을 담은 내부 값 `_Span`을 반환하는 함수들. 클래스나 등록 장치는 만들지 않음 | 새 탐지 방식은 함수 하나를 더해 붙일 수 있다(R14) | 가정 |
| 겹치는 탐지 | R7 순서로 먼저 찾은 것을 남기고, 겹치는 뒤의 탐지는 겹치지 않는 부분만 가림 | 번호가 든 주소처럼 일부만 겹쳐도 나머지가 남지 않는다 | 가정 |
| 전각 숫자와 하이픈류 | 글자 수가 변하지 않는 1:1 변환을 한 사본에서 탐지하고 원문에 치환 | 위치가 어긋나지 않고, 가리지 않는 글자는 원문 그대로 남는다(R1) | 가정 |
| 이름 라벨 | '성명'·'이름' 뒤에 공백이나 콜론이 있어야 함 | '이름으로' 같은 일반 문장을 가리지 않는다 | 가정 |
| 재검증 | 이미 넣은 치환 문구는 탐지에서 제외. 줄바꿈 제거 검사는 R12에 적힌 종류만 수행 | '주소: [주소]'를 남은 개인정보로 오인하지 않는다 | 가정 |
| 단어 목록 | 금융기관, 금액 라벨, 역할 라벨, 시·도 이름을 `masking.py` 상수로 둠 | 한 파일에서만 쓴다 | 가정 |

**새 패키지**: 없음. 표준 라이브러리 `re`만 쓴다.

## 4. 작업 목록
- [ ] **T1** 검토용 문서에서 형식이 분명한 개인정보 가리기 (AC1, AC2)
  - 테스트: `backend/tests/document/test_masking.py` `test_doc02_ac1_review_masks_clear_pii`, `test_doc02_ac2_detections_point_to_replacements`
  - 구현: `schemas.py`에 명세 4장의 모델, `masking.py`에 `mask_for_review`, 탐지와 치환, 치환 후 위치 계산 (R1, R3, R4, R5)
- [ ] **T2** 번호의 여러 표기와 생년월일 구분 (AC3, AC4)
  - 테스트: `test_doc02_ac3_number_formats_are_masked`, `test_doc02_ac4_only_birth_date_is_masked`
  - 구현: `masking.py`에 구분자, 전각 숫자, 번호 경계, 날짜 유효성 처리 (R2, R3, R4)
- [ ] **T3** 이름이나 주소가 없으면 외부 전송 차단 (AC12)
  - 테스트: `test_doc02_ac12_missing_name_or_address_is_blocked`, `test_exception_handler.py`의 parametrize에 새 예외 추가
  - 구현: `exceptions.py`에 `MaskingFailedException`, `masking.py`에 `mask_for_external`과 입력 확인 (R11, E1)
- [ ] **T4** 금액, 계좌번호, 종류를 알 수 없는 번호 구분 (AC5, AC6, AC7)
  - 테스트: `test_doc02_ac5_amounts_are_kept`, `test_doc02_ac6_account_clue_beats_amount_label`, `test_doc02_ac7_unknown_number_is_masked_only_for_external`
  - 구현: `masking.py`에 금액 제외, 적용 순서, 용도별로 가릴 종류 (R1, R5, R6, R7)
- [ ] **T5** 외부 전송용에서 이름과 주소 가리기 (AC10, AC11)
  - 테스트: `test_doc02_ac10_names_are_masked_for_external`, `test_doc02_ac11_addresses_are_masked_for_external`
  - 구현: `masking.py`에 공백을 무시한 값 일치, 라벨, 주소 형식 탐지 (R8, R9)
- [ ] **T6** 검토용에서 거주지 주소의 위치 기록 (AC8, AC9)
  - 테스트: `test_doc02_ac8_only_residence_address_is_recorded`, `test_doc02_ac9_nearest_label_decides_residence`
  - 구현: `masking.py`에서 T5의 주소 형식 탐지를 재사용하고 가장 가까운 라벨로 판정 (R1, R10)
- [ ] **T7** 재검증에 실패하면 외부 전송 차단 (AC13)
  - 테스트: `test_doc02_ac13_remaining_pii_is_blocked`
  - 구현: `masking.py`에 재검증과 종류만 담은 예외 메시지 (R12, E2)
- [ ] **T8** 빈 페이지, 비노출, 네트워크 없는 동작 확인 (AC14, AC15, AC16)
  - 테스트: `test_doc02_ac14_text_without_pii_is_unchanged`, `test_doc02_ac15_pii_is_not_logged_or_saved`, `test_doc02_ac16_works_without_network`
  - 구현: 앞 작업의 코드로 통과하는지 확인하고, 실패하면 `masking.py`를 고침 (R13, R14, E3, E4)

## 5. 검증 명령어
- 작업별: `uv run pytest backend/tests/document/test_masking.py -k "ac1_"`처럼 해당 AC 번호로 실행
- 전체 완료 조건: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
