# DOC-02 개인정보 탐지·마스킹 구현 계획

> 상태: 승인 | 명세: [DOC-02.md](../specs/DOC-02.md) | 수정일: 2026-12-24

## 1. 접근 방법
새 파일 `backend/document/masking.py`에 `mask_for_review`와 `mask_for_external`을 둔다. 탐지 함수들이 텍스트에서 종류와 위치를 찾으면, 공통 치환 함수가 겹치지 않게 골라 치환 문구로 바꾼다. 두 용도는 같은 탐지 함수를 쓰고, 가릴 종류만 다르게 고른다. 외부 전송용은 먼저 이름과 주소가 있는지 확인하고, 치환한 뒤 재검증을 통과해야 텍스트를 반환한다. 입력은 DOC-01의 `ExtractedDocument`를, 예외는 기존 `AppException` 구조를 그대로 쓴다.

AC17~AC25는 이 흐름을 유지한 채 추가한다. 번호, 생년월일, 주소의 정규식을 고치고, 추가 문구 탐지를 `_find_spans`의 마지막 단계로 더한다. 값 일치는 기존 `_valid_values`와 `_loose`를, 겹침 처리는 `_without_overlap`을 재사용한다.

## 2. 파일 구조
| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/core/exceptions.py` | 수정 | `MaskingFailedException` |
| `backend/document/schemas.py` | 수정 | `MaskedPage`, `PiiDetection`, `MaskedDocument` |
| `backend/document/masking.py` | 생성 | 탐지, 치환, 재검증, 서비스 함수 2개 |
| `backend/tests/core/test_exception_handler.py` | 수정 | 기존 parametrize에 새 예외 추가 |
| `backend/tests/document/test_masking.py` | 생성 | AC1~AC25 |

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
| 구분자 | 공백이 붙은 하이픈은 공통 `_SEP`에, 점은 전화번호 패턴에만 넣음 | 점은 날짜와 금액에도 쓰인다 | 가정 |
| 주소 근거의 강도 | `_ADDRESS` 하나에 실제 시·도로 시작하는 형식과 그 밖의 형식을 나란히 두고, 뒤쪽에만 수량 제외를 붙임 | 외부 전송용과 거주지 판정(R10)이 같은 패턴을 계속 함께 쓴다 | 가정 |
| 상세 주소 | 부번, 길, 건물명, 동·층·호, 괄호를 상수 하나로 만들어 주소 형식과 목록의 주소에 함께 씀 | 두 경우의 가리는 범위가 같다(R9) | 가정 |
| 목록 주소의 도로명 | 주소에서 도로명·동·리 이름을 뽑아 번호와 함께 찾음. 띄어쓰기 없이 시·도로 시작하면 행정구역 뒤의 이름도 후보로 씀 | 목록이 `서울특별시강남구가상로12`여도 `가상로 123`을 찾는다 | 가정 |
| 정규식 상한 | 행정구역 반복과 이름 길이에 상한을 둠 | 지금은 `시군구`가 15번 반복된 45자 입력에서 끝나지 않는다. 명세 R9에 반영했다 | 사용자 답변 |
| 추가 문구가 금액이나 수량의 단위를 가림 | `1000000000원`에서 `원을`을 가리는 경우처럼 재검증이 E2로 차단하면 그대로 둠 | 드물고, 문구를 바꾸면 풀리며, 누출이 없는 쪽이다 | 가정 |

**새 패키지**: 없음. 표준 라이브러리 `re`만 쓴다.

## 4. 작업 목록
- [x] **T1** 검토용 문서에서 형식이 분명한 개인정보 가리기 (AC1, AC2)
  - 테스트: `backend/tests/document/test_masking.py` `test_doc02_ac1_review_masks_clear_pii`, `test_doc02_ac2_detections_point_to_replacements`
  - 구현: `schemas.py`에 명세 4장의 모델, `masking.py`에 `mask_for_review`, 탐지와 치환, 치환 후 위치 계산 (R1, R3, R4, R5)
- [x] **T2** 번호의 여러 표기와 생년월일 구분 (AC3, AC4)
  - 테스트: `test_doc02_ac3_number_formats_are_masked`, `test_doc02_ac4_only_birth_date_is_masked`
  - 구현: `masking.py`에 구분자, 전각 숫자, 번호 경계, 날짜 유효성 처리 (R2, R3, R4)
- [x] **T3** 이름이나 주소가 없으면 외부 전송 차단 (AC12)
  - 테스트: `test_doc02_ac12_missing_name_or_address_is_blocked`, `test_exception_handler.py`의 parametrize에 새 예외 추가
  - 구현: `exceptions.py`에 `MaskingFailedException`, `masking.py`에 `mask_for_external`과 입력 확인 (R11, E1)
- [x] **T4** 금액, 계좌번호, 종류를 알 수 없는 번호 구분 (AC5, AC6, AC7)
  - 테스트: `test_doc02_ac5_amounts_are_kept`, `test_doc02_ac6_account_clue_beats_amount_label`, `test_doc02_ac7_unknown_number_is_masked_only_for_external`
  - 구현: `masking.py`에 금액 제외, 적용 순서, 용도별로 가릴 종류 (R1, R5, R6, R7)
- [x] **T5** 외부 전송용에서 이름과 주소 가리기 (AC10, AC11)
  - 테스트: `test_doc02_ac10_names_are_masked_for_external`, `test_doc02_ac11_addresses_are_masked_for_external`
  - 구현: `masking.py`에 공백을 무시한 값 일치, 라벨, 주소 형식 탐지 (R8, R9)
- [x] **T6** 검토용에서 거주지 주소의 위치 기록 (AC8, AC9)
  - 테스트: `test_doc02_ac8_only_residence_address_is_recorded`, `test_doc02_ac9_nearest_label_decides_residence`
  - 구현: `masking.py`에서 T5의 주소 형식 탐지를 재사용하고 가장 가까운 라벨로 판정 (R1, R10)
- [x] **T7** 재검증에 실패하면 외부 전송 차단 (AC13)
  - 테스트: `test_doc02_ac13_remaining_pii_is_blocked`
  - 구현: `masking.py`에 재검증과 종류만 담은 예외 메시지 (R12, E2)
- [x] **T8** 빈 페이지, 비노출, 네트워크 없는 동작 확인 (AC14, AC15, AC16)
  - 테스트: `test_doc02_ac14_text_without_pii_is_unchanged`, `test_doc02_ac15_pii_is_not_logged_or_saved`, `test_doc02_ac16_works_without_network`
  - 구현: 앞 작업의 코드로 통과하는지 확인하고, 실패하면 `masking.py`를 고침 (R13, R14, E3, E4)
- [x] **T9** 전화번호·주민등록번호 구분자와 생년월일 표기 확장 (AC17, AC18)
  - 테스트: `test_doc02_ac17_number_separators_are_masked`, `test_doc02_ac18_birth_word_after_date`
  - 구현: `masking.py`의 `_SEP`, `_PHONE`, `_BIRTH` (R2, R3, R4)
- [x] **T10** 반복된 글자에서도 주소 탐지 끝내기 (AC25)
  - 테스트: `test_doc02_ac25_long_repeated_text_finishes`. 고치기 전에는 끝나지 않으므로 별도 프로세스에서 시간 제한을 두고 실행한다.
  - 구현: `masking.py`의 `_STREET`, `_ADDRESS`에 반복과 길이 상한 (R9)
- [x] **T11** 수량 표현과 실제 주소 구분 (AC20, AC24)
  - 테스트: `test_doc02_ac20_quantities_are_kept`, `test_doc02_ac24_real_addresses_are_not_missed`
  - 구현: `masking.py`에 수량 단위 상수, `_ADDRESS`를 근거의 강도에 따라 구분. 거주지 판정은 기존 AC8, AC9 테스트로 확인 (R9, R10)
- [x] **T12** 목록 주소에 이어진 번호와 상세 주소 가리기 (AC19)
  - 테스트: `test_doc02_ac19_listed_address_is_fully_masked`. 띄어쓰기 없는 목록 주소도 넣는다. 기존 `test_doc02_ac11_addresses_are_masked_for_external`의 `가상로 123 건물` 기대값을 `[주소] 건물`로 바꾼다.
  - 구현: `masking.py`에 상세 주소 상수, 도로명 추출, `_find_addresses` 수정 (R7, R9)
- [x] **T13** 사용자가 추가한 문구 가리기와 재검증 (AC21, AC22, AC23)
  - 테스트: `test_doc02_ac21_extra_phrases_are_masked`, `test_doc02_ac22_extra_phrases_do_not_skip_verification`, `test_doc02_ac23_same_input_gives_same_text`
  - 구현: `masking.py`의 `_LABELS`, `mask_for_external`, `_find_spans`, `_verify`에 `extra_phrases` 추가. E2 메시지의 종류 이름은 '추가로 가릴 문구' (R7, R12, R14, R15, E2)

## 5. 검증 명령어
- 작업별: `uv run pytest backend/tests/document/test_masking.py -k "ac1_"`처럼 해당 AC 번호로 실행
- 전체 완료 조건: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
