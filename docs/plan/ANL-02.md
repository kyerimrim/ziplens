# ANL-02 등기부 구조화 구현 계획

> 상태: 승인 | 명세: [ANL-02.md](../specs/ANL-02.md) | 수정일: 2026-12-28

## 1. 접근 방법
새 패키지 `backend/analysis/registry/`에 `structure_registry(document: ExtractedDocument) -> RegistryExtraction`을 둔다. `mask_for_review`로 문서 전체를 마스킹한 뒤 줄 목록으로 바꾸고, 표제부·갑구·을구·요약으로 나눈다. 갑구와 을구를 등기 단위로 나누고 등기목적을 해석해, 말소 여부를 먼저 정한다. 그 결과로 현재 소유자와 권리 목록을 만들고 마지막에 요약과 대조한다. 줄·`Field` 조립, 금액·날짜 변환, 원문 번호 찾기는 ANL-01의 코드를 공용 모듈로 옮겨 함께 쓴다.

## 2. 파일 구조
| 경로 | 구분 | 역할 |
|---|---|---|
| `backend/analysis/common.py` | 생성 | `contract/common.py`를 옮김. 줄·값 타입, `Field` 조립, 재마스킹. `parties.py`의 `_resident_numbers`, `_front`도 옮김 |
| `backend/analysis/values.py` | 생성 | `contract/fields.py`의 금액·날짜 변환을 옮김 |
| `backend/analysis/contract/common.py` | 삭제 | `analysis/common.py`로 옮김 |
| `backend/analysis/contract/parser.py`, `parties.py`, `fields.py` | 수정 | 옮긴 함수의 import. 동작은 그대로 |
| `backend/analysis/schemas.py` | 수정 | 명세 4장의 모델 추가 |
| `backend/analysis/registry/__init__.py` | 생성 | `structure_registry` 다시 내보내기 |
| `backend/analysis/registry/parser.py` | 생성 | 전체 흐름과 결과 조립 |
| `backend/analysis/registry/sections.py` | 생성 | 줄 목록, 반복 문구 제거, 구역 나누기 |
| `backend/analysis/registry/entries.py` | 생성 | 구역을 등기로 나누고 등기목적(대상 번호, 종류, 동작) 해석 |
| `backend/analysis/registry/fields.py` | 생성 | 주소, 도로명주소, 열람·발급일 |
| `backend/analysis/registry/cancellation.py` | 생성 | 등기별 말소·일부 말소·판단 불가와 근거 |
| `backend/analysis/registry/owners.py` | 생성 | 현재 소유자, 합치기, 앞 6자리 연결 |
| `backend/analysis/registry/rights.py` | 생성 | 권리 목록 3개, 채권최고액, 목록의 값과 신뢰도 |
| `backend/analysis/registry/summary.py` | 생성 | 요약 읽기, 권리·소유자와 대조 |
| `backend/tests/analysis/helpers.py` | 생성 | `test_contract.py`의 문서 생성·문자열 수집 헬퍼를 옮겨 함께 씀 |
| `backend/tests/analysis/test_contract.py` | 수정 | 옮긴 헬퍼의 import만 |
| `backend/tests/analysis/registry_samples.py` | 생성 | 집합건물·일반 건물의 가상 등기부 줄 |
| `backend/tests/analysis/test_registry.py` | 생성 | 구역, 주소, 날짜, 소유자, 전체 추출 |
| `backend/tests/analysis/test_registry_rights.py` | 생성 | 권리, 말소, 목록 값, 요약 대조 |
| `backend/tests/analysis/test_registry_safety.py` | 생성 | 개인정보, 메모리, 네트워크, 비정상 입력, 성능 |

의존 방향: `parser` → `summary` → `owners`·`rights` → `cancellation` → `entries` → `sections` → `analysis/common`. `parser`는 `fields`도 쓰고, `fields`는 `sections`, `values`, `common`을, `rights`는 `values`를 쓴다. `registry`와 `contract`는 서로 import하지 않는다.

## 3. 기술 결정
| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 빠진 표기 | 명세 R3, R6에 옛 번호, 한 칸의 여러 등기, 공유자 전원 이전을 보완 | 신탁과 옛 등기를 놓치지 않는다 | 사용자 답변 |
| 공용 코드 | `analysis/common.py`, `values.py`로 옮기고 복사하지 않음 | 두 기능이 실제로 공유한다. `registry`가 `contract`를 import하면 책임이 섞인다 | 가정 |
| ANL-01 보호 | T1에서 옮기기만 하고 기존 테스트의 검증 내용을 바꾸지 않음 | 완료된 기능의 동작을 유지한다 | 가정 |
| 책임별 분리 | `registry/`를 8개 모듈로 나눔 | 한 파일이면 500줄을 넘고, 말소 판단을 소유자와 권리가 함께 쓴다 | 가정 |
| 말소를 먼저 계산 | 소유자·권리보다 먼저 등기별 상태를 정함 | 말소된 소유권 이전과 금액 변경에도 같은 규칙을 쓴다 | 가정 |
| 소유권 말소가 불명확함 | 말소 대상인 소유권 등기를 알 수 없으면 R8, E8로 처리 | 틀린 소유자를 확정하지 않는다 | 가정 |
| 지분 대상 등기 | '2번김철수지분가압류'는 `기타`가 아니라 `가압류` | 소유권 지분에 대한 제한이며 R12의 '알 수 없는 등기'가 아니다 | 가정 |
| 본문을 못 읽고 요약에만 권리가 있음 | 목록에 `UNKNOWN`으로 담고 목록은 `low` | R17의 `None`과 R13의 '목록에 더한다'가 겹칠 때 찾은 위험을 보여 준다 | 가정 |
| 요약에만 있는 권리의 위치 | 목록의 끝 | 본문 순서를 알 수 없다 | 가정 |
| 이름 상한 | 등기부 50자. ANL-01의 20자는 그대로 | 명세 R20 | 가정 |
| 테스트 문서 | AC1은 PyMuPDF로 만든 PDF를 `extract_document`에 통과시키고, 나머지는 `PageText`를 직접 만듦 | ANL-01과 같은 방식이며 실제 줄 나뉨을 확인한다 | 가정 |

**새 패키지**: 없음

## 4. 작업 목록
테스트 경로는 `backend/tests/analysis/`, 구현 경로는 `backend/analysis/` 기준이다.

- [x] **T1** (준비) 공용 코드와 테스트 헬퍼 옮기기
  - 테스트: 기존 `test_contract.py`가 import 외의 수정 없이 통과
  - 구현: `common.py`, `values.py`, `helpers.py`로 옮기고 `contract/`의 import를 고침
- [x] **T2** 등기부가 아닌 문서에서 빈 결과 반환 (AC23)
  - 테스트: `test_registry.py` `test_anl02_ac23_unrelated_text_gives_empty_fields`
  - 구현: `schemas.py`의 모델, `registry/sections.py`의 줄·구역, `parser.py`의 뼈대 (R1, R2, R18, E1, E2, E7)
- [x] **T3** 등기를 나누고 권리 종류 정하기 (AC3, AC10)
  - 테스트: `test_registry_rights.py` `test_anl02_ac3_entry_continues_across_pages`, `test_anl02_ac3_old_number_and_two_entries_in_one_rank`, `test_anl02_ac10_right_kinds`. AC3의 수탁자 확인은 T7에서 추가
  - 구현: `entries.py`의 등기 나누기와 등기목적 해석, `rights.py`의 목록과 `right_id` (R2, R3, R10, R16)
- [x] **T4** 주소와 열람·발급일 (AC2, AC4)
  - 테스트: `test_registry.py` `test_anl02_ac2_address_sources`, `test_anl02_ac4_issued_date`
  - 구현: `registry/fields.py` (R4, R5, R14). AC2의 전체 항목 비교는 T13에서 추가
- [x] **T5** 말소와 판단 불가 (AC12, AC13, AC14)
  - 테스트: `test_registry_rights.py` `test_anl02_ac12_cancel_within_section`, `test_anl02_ac13_partial_restored_and_related`, `test_anl02_ac14_unclear_cancel_is_unknown`
  - 구현: `cancellation.py`, `rights.py`의 `status`와 근거 원문 (R10, R11, R12, R15, R16, E5)
- [x] **T6** 채권최고액과 변경등기 (AC11)
  - 테스트: `test_registry_rights.py` `test_anl02_ac11_max_claim_amount`
  - 구현: `rights.py`의 금액. `values.py`의 변환을 재사용 (R10, R14, E3, E4)
- [x] **T7** 현재 소유자 (AC5, AC6)
  - 테스트: `test_registry.py` `test_anl02_ac5_current_owners`, `test_anl02_ac6_cancelled_renamed_and_trust`
  - 구현: `owners.py`의 이전·지분·표시변경 적용 (R6)
- [x] **T8** 같은 이름의 소유자와 앞 6자리 (AC7, AC9)
  - 테스트: `test_registry.py` `test_anl02_ac7_same_name_owners`, `test_anl02_ac9_owner_front_numbers`
  - 구현: `owners.py`의 합치기와 `OwnerIdentifier` (R7, R9)
- [x] **T9** 권리 없음과 추출 실패 구분 (AC18, AC19)
  - 테스트: `test_registry_rights.py` `test_anl02_ac18_empty_or_none_lists`, `test_anl02_ac19_missing_rank_lowers_list`
  - 구현: `rights.py`의 목록 값과 신뢰도, `sections.py`의 '기록사항 없음'과 제목 종류 (R17)
- [x] **T10** 읽지 못한 페이지 (AC15)
  - 테스트: `test_registry_rights.py` `test_anl02_ac15_unreadable_pages`
  - 구현: `cancellation.py`, `rights.py`, `owners.py`의 끊김 처리 (R3, R12, R17, R21, E6)
- [x] **T11** 요약의 권리와 대조 (AC16, AC17, AC25)
  - 테스트: `test_registry_rights.py` `test_anl02_ac16_summary_status_mismatch`, `test_anl02_ac17_summary_does_not_lower_confidence`, `test_anl02_ac25_summary_identification`
  - 구현: `summary.py`의 식별과 비교 (R13, R14, E5)
- [x] **T12** 소유자 미확정 (AC8)
  - 테스트: `test_registry.py` `test_anl02_ac8_undetermined_owner`
  - 구현: `owners.py`의 충돌 상태, `summary.py`의 이름 비교 (R8, E8)
- [x] **T13** 두 종류의 전체 추출과 확인 상태 (AC1, AC2, AC27)
  - 테스트: `test_registry.py` `test_anl02_ac1_condominium_pdf`, `test_anl02_ac1_split_cells`, `test_anl02_ac2_building_form`, `test_anl02_ac27_confirmed_is_independent`
  - 구현: `registry_samples.py`의 가상 등기부. 실패하면 해당 모듈을 고침 (R1~R6, R10, R15, R22)
- [x] **T14** 화면용 문자열과 출력의 개인정보 가리기 (AC20)
  - 테스트: `test_registry_safety.py` `test_anl02_ac20_no_pii_in_any_string`, `test_anl02_ac20_nothing_is_logged_or_saved`
  - 구현: 이은 문자열의 재마스킹과 이름·주소의 치환 문구 제거 확인, `schemas.py`의 출력 제한 (R18, R19)
- [x] **T15** 번호를 남기지 않고 네트워크 없이 동작 (AC21, AC22)
  - 테스트: `test_registry_safety.py` `test_anl02_ac21_identifier_is_not_retained`, `test_anl02_ac22_works_without_network`
  - 구현: 앞 작업의 코드로 확인하고, 실패하면 고침 (R1, R19)
- [x] **T16** 비정상 입력과 20페이지 성능 (AC24, AC26)
  - 테스트: `test_registry_safety.py` `test_anl02_ac24_long_repeated_text_finishes`, `test_anl02_ac24_oversized_values_are_rejected`, `test_anl02_ac26_twenty_pages_within_ten_seconds`
  - 구현: 정규식 반복의 상한, 이름·주소 상한 (R20, E3)

- [x] **T17** (대조) 긴 숫자 반복 입력의 지연 수정 (AC24)
  - 구현: `backend/document/masking.py`의 `_find_excluded`가 앞 100자만 검색
- [x] **T18** (대조) 이어 붙인 주소와 원문을 다시 마스킹 (R18)
  - 테스트: `test_registry_safety.py` `test_anl02_ac20_joined_address_is_masked_again`
- [x] **T19** (대조) 요약의 변경등기 행을 주등기와 합침 (R13)
  - 테스트: `test_registry_rights.py` `test_anl02_ac16_summary_change_row_is_same_right`

모두 끝나면 `feature.md` 기능 목록의 ANL-02를 `[x]`로 바꾼다.

## 5. 검증 명령어
- T1: `uv run pytest backend/tests/analysis/test_contract.py`
- 작업별: `uv run pytest backend/tests/analysis -k "anl02_ac12_"`처럼 해당 AC 번호로 실행
- 전체 완료 조건: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
