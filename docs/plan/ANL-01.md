# ANL-01 계약서 구조화 구현 계획

> 상태: 승인 | 명세: [ANL-01.md](../specs/ANL-01.md) | 수정일: 2026-12-28

## 1. 접근 방법
새 패키지 `backend/analysis/contract/`에 `structure_contract(document: ExtractedDocument) -> ContractExtraction`을 둔다. 먼저 DOC-02의 `mask_for_review`로 문서 전체를 마스킹하고, 마스킹한 텍스트를 페이지 번호와 추출 방식이 붙은 줄 목록으로 바꾼다. 줄 목록에서 제외할 구역(별지, 이전 계약 칸)을 빼고 본문, 특약란, 서명란으로 나눈 뒤 항목별 함수가 값을 찾아 `Field`를 만든다. 원문은 임대인의 주민등록번호를 찾을 때만 쓰며, 마스킹 결과의 `resident_number` 탐지 순서와 짝지어 어느 임대인의 번호인지 정한다. 앞 6자리는 `LandlordIdentifier`에만 담고, 13자리는 같은 사람인지 판단하는 함수 안에서만 쓴다.

## 2. 파일 구조
| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/analysis/__init__.py` | 생성 | 패키지 표시 |
| `backend/analysis/schemas.py` | 생성 | 명세 4장의 모델 |
| `backend/analysis/contract/__init__.py` | 생성 | `structure_contract` 다시 내보내기 |
| `backend/analysis/contract/common.py` | 생성 | 여러 모듈이 함께 쓰는 줄·값 타입과 `Field` 조립 |
| `backend/analysis/contract/parser.py` | 생성 | 전체 분석 흐름, 줄·구역 나누기, 특약 추출 |
| `backend/analysis/contract/parties.py` | 생성 | 당사자 추출, 주민등록번호 앞 6자리 연결 |
| `backend/analysis/contract/fields.py` | 생성 | 소재지·금액·날짜 추출과 변환 |
| `backend/document/masking.py` | 수정 | `find_resident_numbers` 추가. 기존 함수의 동작은 바꾸지 않음 |
| `backend/tests/analysis/contract_samples.py` | 생성 | 두 양식의 가상 계약서 줄을 만드는 함수 |
| `backend/tests/analysis/test_contract.py` | 생성 | AC1~AC31 |

## 3. 기술 결정
| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 실제 서식과의 차이 | 명세 R2~R6을 먼저 보완 | 실제 서식에서 ★필드가 틀리거나 비는 것을 막는다 | 사용자 답변 |
| 파일 위치 | `service.py`가 아닌 `contract/` 패키지 | 같은 폴더에 등기부 구조화(ANL-02)가 들어온다 | 가정 |
| 책임별 분리 | `common`·`parser`·`parties`·`fields`. 의존 방향은 `parser` → `parties`·`fields` → `common` | 760줄 파일의 가독성을 높인다. 공통 요소를 `common`에 두어 순환 참조를 막는다 | 사용자 답변 |
| `Field` 이름 충돌 | `schemas.py`에서 pydantic의 `Field`를 `PydanticField`로 import | 명세의 모델 이름 `Field[T]`를 지킨다 | 가정 |
| 앞 6자리 숨기기 | `repr=False`, `exclude=True`, `hide_input_in_errors=True` | 출력과 직렬화, 오류 메시지에 값이 없음을 pydantic 2.14로 확인했다. 단, `ValidationError.errors()`에는 입력값이 남으므로 이 결과를 로그나 응답에 쓰지 않는다 | 가정 |
| 원문 번호와 위치 연결 | 페이지마다 원문 번호의 개수와 `resident_number` 탐지 개수가 같을 때만 순서대로 짝지음. 다르면 `None` | 치환으로 글자 위치가 바뀐다. 확실하지 않은 번호를 다른 사람에게 붙이지 않는다 | 가정 |
| 원문 번호 찾기 | `masking.py`에 탐지 조건을 함께 쓰는 `find_resident_numbers(text) -> list[str]` 추가 | 정규식을 복사하면 두 곳의 조건이 어긋난다 | 가정 |
| 라벨의 경계 | 줄 처음이나 구분 기호·넓은 공백 뒤에 있고, 뒤에 조사가 붙지 않은 것만 라벨로 봄 | "보증금을 반환" 같은 조항이나 "사무소소재지"를 라벨로 오인하지 않는다 | 가정 |
| 세로 라벨 | 한 글자 줄이 이어져 역할 이름이 될 때만 한 줄로 합침 | 다른 한 글자 줄은 바꾸지 않는다 | 가정 |
| 다시 마스킹 | 여러 줄을 이은 문자열에만 `mask_for_review`를 한 번 더 적용 | 한 줄은 이미 마스킹됐고, 긴 입력에서 이 함수가 느리다 | 가정 |
| 숫자 변환 | 자릿수가 상한을 넘으면 `int()`를 부르지 않고 E8로 처리 | Python은 4,300자리를 넘는 문자열 변환에서 예외를 낸다 | 가정 |
| 테스트 문서 | AC1은 PyMuPDF 내장 글꼴 `korea`로 만든 PDF를 `extract_document`에 통과시키고, 나머지는 `PageText`를 직접 만듦 | 실제 줄 나뉨까지 확인하면서 나머지 테스트는 빠르게 유지한다. 새 패키지도 필요 없다 | 가정 |

**새 패키지**: 없음

## 4. 작업 목록
- [x] **T1** 계약서가 아닌 문서에서 빈 결과 반환 (AC20)
  - 테스트: `backend/tests/analysis/test_contract.py` `test_anl01_ac20_unrelated_text_gives_empty_fields`
  - 구현: `schemas.py`에 명세 4장의 모델, `contract.py`에 마스킹한 줄 목록과 `structure_contract`의 뼈대 (R1, R12, E1, E2, E6)
- [x] **T2** 보증금과 월세 추출 (AC3, AC8, AC9)
  - 테스트: `test_anl01_ac3_label_value_within_two_lines`, `test_anl01_ac8_amount_notations`, `test_anl01_ac9_amount_conflict_is_blank`
  - 구현: `contract.py`에 라벨 찾기, 금액 변환, 충돌 처리, 신뢰도 (R2, R6, R9, R10, E4)
- [x] **T3** 특약란을 나누고 특약 목록 만들기 (AC4, AC12, AC13)
  - 테스트: `test_anl01_ac4_special_terms_are_not_contract_values`, `test_anl01_ac12_terms_split_by_marker`, `test_anl01_ac13_terms_none_empty_and_unmarked`
  - 구현: `contract.py`에 본문·특약란·서명란 구분, 특약 나누기 (R3, R8, R10, E7)
- [x] **T4** 소재지와 기간, 계약일 추출 (AC5, AC10, AC11)
  - 테스트: `test_anl01_ac5_leased_part_is_appended_once`, `test_anl01_ac10_period_notations`, `test_anl01_ac11_invalid_or_reversed_dates`
  - 구현: `contract.py`에 소재지와 임차·임대할 부분, 날짜 변환, 기간과 계약일 (R4, R7, R10, E3)
- [x] **T5** 당사자 추출과 머리말 이름 대조 (AC6, AC7)
  - 테스트: `test_anl01_ac6_parties_in_order`, `test_anl01_ac7_header_and_signature_names`
  - 구현: `contract.py`에 서명란의 역할 구역과 당사자 나누기, `party_id`, 머리말 이름 (R5, R9, E2, E4)
- [x] **T6** 임대인의 주민등록번호 앞 6자리 연결과 숨기기 (AC15, AC16, AC24)
  - 테스트: `test_anl01_ac15_landlord_front_numbers`, `test_anl01_ac16_front_number_is_hidden`, `test_anl01_ac24_party_id_links_identifier`
  - 구현: `masking.py`에 `find_resident_numbers`, `contract.py`에 번호와 임대인 연결, `schemas.py`의 출력 제한. 기존 DOC-02 테스트가 그대로 통과하는지 확인 (R11, R13, R16)
- [x] **T7** 이름이 같은 임대인 구분과 합치기 (AC22, AC23)
  - 테스트: `test_anl01_ac22_same_name_is_not_merged`, `test_anl01_ac23_same_number_is_merged_and_unclear_owner_is_blank`
  - 구현: `contract.py`에 13자리 비교, 주소 충돌, 라벨 구성이 다른 당사자 처리 (R5, R9, E4)
- [x] **T8** 화면용 문자열 전체의 개인정보 가리기 (AC17, AC21)
  - 테스트: `test_anl01_ac17_no_pii_in_any_string` (모든 문자열을 재귀로 모으는 헬퍼 사용), `test_anl01_ac21_masking_keeps_context`
  - 구현: `contract.py`에 이은 문자열의 재마스킹, 이름·주소 값의 치환 문구 제거 (R12)
- [x] **T9** 읽지 못한 페이지와 부분 추출 상태 (AC14, AC27)
  - 테스트: `test_anl01_ac14_unreadable_pages_are_reported`, `test_anl01_ac27_lines_do_not_cross_unreadable_page`
  - 구현: `contract.py`에 `unreadable_pages`, 페이지 끊김 처리, 특약의 `low`와 `None` (R8, R18, E5)
- [x] **T10** 실제 서식의 별지, 이전 계약 칸, 세로 라벨, 안내 문구 처리 (AC29, AC30)
  - 테스트: `test_anl01_ac29_appendix_and_previous_contract_are_ignored`, `test_anl01_ac30_form_layout_noise_is_skipped`
  - 구현: `contract.py`의 줄 목록 단계에서 제외 구역과 건너뛸 줄, 세로 라벨 합치기, 중개사 칸 앞에서 서명란 종료 (R2, R3, R4, R5, R8)
- [x] **T11** 두 양식의 전체 항목 추출 (AC1, AC2)
  - 테스트: `test_anl01_ac1_standard_form_pdf`, `test_anl01_ac2_realtor_form`
  - 구현: `contract_samples.py`에 두 양식의 실제 라벨 순서와 조항을 따른 가상 계약서. 앞 작업의 코드로 통과하는지 확인하고, 실패하면 `contract.py`를 고침 (R1, R4~R8, R10)
- [x] **T12** 반복되거나 비정상적인 입력 처리 (AC25, AC26)
  - 테스트: `test_anl01_ac25_long_repeated_text_finishes` (DOC-02 AC25처럼 별도 프로세스에 시간 제한), `test_anl01_ac26_oversized_values_are_rejected`
  - 구현: `contract.py`에 이름·주소·금액 상한과 `source_text` 200자 제한, 정규식 반복의 상한 (R6, R17, E8)
- [x] **T13** 문서 내용을 남기지 않고 네트워크 없이 동작 (AC18, AC19, AC28)
  - 테스트: `test_anl01_ac18_nothing_is_logged_or_saved`, `test_anl01_ac19_works_without_network`, `test_anl01_ac28_identifier_is_not_retained`
  - 구현: 앞 작업의 코드로 통과하는지 확인하고, 실패하면 `contract.py`를 고침 (R1, R14, R15)
- [x] **T14** (대조) 모든 모델의 검증 오류에서 입력값 숨기기, 번호만 있는 임대인의 앞 6자리 유지 (R5, R11, R14)
  - 테스트: `test_anl01_ac16_validation_errors_hide_input`, `test_anl01_ac15_number_without_name_is_kept`
  - 구현: `schemas.py`의 공통 설정, `contract.py`의 당사자 거르는 조건과 안 쓰는 상수 제거
- [x] **T15** 변환할 수 없는 금액을 형식 오류로 처리 (AC31)
  - 테스트: `test_anl01_ac31_unconvertible_amount_is_format_error`, `test_anl01_ac31_blank_or_clause_is_not_found`
  - 구현: `contract.py`의 금액 라벨 처리 (R6, E1, E3)

- [x] **T16** `contract.py`를 책임별 모듈로 분리. 동작은 바꾸지 않음
  - 테스트: 기존 테스트를 수정 없이 통과하고, 분리 전후의 결과가 같음
  - 구현: `contract/` 패키지. T1~T15의 `contract.py`는 분리 전 파일이다

R15의 비교·폐기와 R16의 무효화 가운데 DOC-03이 맡는 부분은 이 계획에 넣지 않는다.

## 5. 검증 명령어
- 작업별: `uv run pytest backend/tests/analysis/test_contract.py -k "ac20_"`처럼 해당 AC 번호로 실행
- T6 이후: `uv run pytest backend/tests/document/test_masking.py`로 DOC-02가 그대로인지 확인
- 시간이 걸리는 AC25는 `-k "ac25_"`와 `-k "not ac25_"`로 나누어 실행할 수 있다
- 전체 완료 조건: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
