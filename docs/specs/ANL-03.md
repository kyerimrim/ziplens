# ANL-03 문서 대조 규칙

> 상태: 승인 | 우선순위: [필수] | 의존: DOC-03 | 수정일: 2026-12-28

## 1. 목적
임차인이 확인한 계약서와 등기부의 값을 정해진 규칙으로 대조해, 계약 전에 다시 확인할 차이와 권리를 근거와 함께 알려 준다. 결과는 기본 결과 화면(RPT-01)이 보여 준다.

## 2. 범위 제외
- `/analyze` 엔드포인트, 결과의 집계와 표시, 면책 문구 (RPT-01)
- 특약 점검과 근거 조문 (ANL-04)
- 사기 확률, 가중치로 만든 위험 점수, 계약의 안전 여부 판단
- 보증금과 집값·채권최고액의 비교 (실거래가는 RPT-03), 계약서만으로 하는 점검(기간, 금액의 적정성)
- 대리인의 권한 확인, 소유 지분의 비율에 따른 판정
- 외부 API를 이용한 지번·도로명주소 변환 (추후 구현)
- 외부 LLM 호출

## 3. 입력
`check_documents(data: AnalysisInput, now: datetime) -> DocumentCheckResult`

| 이름 | 타입 | 필수 | 설명·제약 |
|---|---|---|---|
| `data` | `AnalysisInput` (DOC-03) | 예 | 분석 준비 함수가 돌려준 값. `contract`, `registry`, `identity_matches`, `pending_fields`만 쓴다 |
| `now` | `datetime` | 예 | 분석을 실행한 시각. 시간대가 있어야 한다. UTC+9의 날짜로 바꾼 값을 '분석일'로 쓴다 |

## 4. 출력
`SignalStatus`, `Signal`, `SignalEvidence`는 ANL-04와 함께 쓰는 공통 모델이다.

| 모델 | 필드 |
|---|---|
| `SignalStatus` | Enum: `확인 필요`, `신호 없음`, `점검 보류` |
| `Signal` | `signal_id: str`, `rule_id: str`, `status: SignalStatus`, `reason_code: str`, `reason: str`, `evidence: list[SignalEvidence]` |
| `SignalEvidence` | `path: str`, `value: str \| None`, `source_text: str \| None`, `confirmed: bool` |
| `DocumentCheckResult` | `signals: list[Signal]`, `cancelled_rights: list[str]`(상태가 말소로 확인된 권리의 경로), `analysis_date: date`(분석 기준일), `issued_date: date \| None`(등기부 열람·발급일), `elapsed_days: int \| None`(경과 일수) |

- `path`는 DOC-03의 `PendingField.path`와 같은 표기다. 권리 자체는 `registry.mortgages[mortgage-1]`처럼 쓴다.
- `signal_id`는 `{rule_id}:{대상 경로}`다. 예: `MORTGAGE:registry.mortgages[mortgage-1]`. 주소는 `ADDRESS:contract.property_address`, 발급일은 `ISSUED_DATE:registry.issued_date`다. 문서가 없어 보류하면 대상 경로는 `contract` 또는 `registry`다.
- `evidence`는 판정에 쓴 필드의 현재 값과 원문이다. 사용자가 직접 입력해 원문이 없으면 `source_text`는 `None`이다. 신원 비교의 `path`는 해당 임대인과 소유자의 `name`이다.
- `SignalEvidence.confirmed`는 그 필드가 보류가 아니면 `true`다. 권리의 `kind`, `rank_number`, `partially_cancelled`는 자체 확인이 없으므로 목록이 보류가 아닐 때만 `true`다(ANL-02의 R22). RPT-01은 `false`인 값을 확인된 사실처럼 보여 주지 않는다.
- `issued_date`는 미확인이거나 미래 날짜여도 현재 값을 그대로 담는다. 확인 여부는 `ISSUED_DATE` Signal로 안다. 세 날짜 정보의 조건은 R21을 따른다.
- `rule_id`는 `ADDRESS`, `OWNER`, `IDENTITY`, `GAPGU_RIGHT`, `MORTGAGE`, `EULGU_RIGHT`, `ISSUED_DATE`다.

`reason_code`

| 규칙 | `확인 필요` | `신호 없음` | `점검 보류` |
|---|---|---|---|
| `ADDRESS` | `ADDRESS_MISMATCH`, `UNIT_MISMATCH` | `ADDRESS_MATCH`, `ADDRESS_MATCH_NO_UNIT` | `ADDRESS_INCOMPLETE`, `UNIT_MISSING`, `ROAD_ADDRESS_UNAVAILABLE`, `ADDRESS_TYPE_MISMATCH`, `ADDRESS_UNPARSABLE` |
| `OWNER` | `LANDLORD_NOT_OWNER`, `OWNER_NOT_IN_CONTRACT` | `OWNER_MATCH` | `NAME_AMBIGUOUS`, `NAME_UNCONFIRMED` |
| `IDENTITY` | `IDENTITY_MISMATCH` | `IDENTITY_MATCH` | `IDENTITY_UNAVAILABLE`, `NAME_AMBIGUOUS` |
| `GAPGU_RIGHT`, `MORTGAGE`, `EULGU_RIGHT` | `RIGHT_ACTIVE` | `NO_ACTIVE_RIGHT` | 공통 코드만 |
| `ISSUED_DATE` | `REGISTRY_OUTDATED` | `REGISTRY_ISSUED_TODAY` | `ISSUED_DATE_IN_FUTURE` |

`점검 보류`의 공통 코드는 `DOCUMENT_MISSING`(문서 없음), `FIELD_MISSING`, `FIELD_UNKNOWN`, `FIELD_UNCONFIRMED`다. 뒤의 셋은 `PendingField.reason`의 `missing`, `unknown`, `unconfirmed`에 대응한다.

## 5. 처리 규칙
**공통**
- R1. 규칙은 서로 독립이다. 한 규칙이 보류되거나 `확인 필요`여도 나머지 규칙의 결과는 바뀌지 않는다. `signals`는 `ADDRESS`, `OWNER`, `IDENTITY`, `GAPGU_RIGHT`, `MORTGAGE`, `EULGU_RIGHT`, `ISSUED_DATE` 순서이고, 규칙 안에서는 문서의 목록 순서다. `signal_id`는 겹치지 않는다.
- R2. 판정에 쓰는 필드가 `pending_fields`에 있으면 그 필드를 쓰는 Signal만 `점검 보류`다. 보류 여부를 스스로 다시 계산하지 않는다.
  - `pending_fields`에 담기지 않는 `road_address`와 `issued_date`는 값이 `None`이면 값 없음, `confirmed=false`면 미확인으로 본다.
  - 보류 사유가 여럿이면 값 없음, 상태 불명, 미확인 순서로 먼저 해당하는 코드를 쓴다.
- R3. 문서가 없으면 그 문서가 필요한 규칙마다 `DOCUMENT_MISSING` Signal을 1개만 낸다. 계약서가 필요한 규칙은 `ADDRESS`, `OWNER`, `IDENTITY`이고, 등기부는 모든 규칙에 필요하다.
- R4. `reason`은 `reason_code`마다 정해진 한국어 문구다.
  - 이름, 주소, 금액, 날짜의 값을 넣지 않는다. 값은 `evidence`에만 담는다.
  - '안전', 확률, 점수, 전세사기 여부를 적지 않는다.
  - `ADDRESS`의 불일치와 비교 불가는 서로 다른 문구를 쓴다.
- R5. 문서 내용과 결과를 저장하거나 로그와 예외 메시지에 남기지 않는다. 네트워크와 DB를 쓰지 않고 `data`를 바꾸지 않는다. 모델은 검증 오류에 입력값을 넣지 않는다.

**주소 (`ADDRESS`, Signal 1개)**
- R6. 두 주소를 구성 요소로 나누어 요소마다 같은지 비교한다. 유사도로 판정하지 않는다.
  - 지번주소: 시·도, 시·군·구, 읍·면, 동·리·가, 산 여부, 본번, 부번
  - 도로명주소: 시·도, 시·군·구, 읍·면, 도로명, 지하 여부, 건물 본번, 건물 부번
  - 건물 안의 위치: 동, 층, 호
- R7. 비교용 사본에서만 다음 표기 차이를 없앤다. `evidence`에는 원래 값을 담는다.
  - 전각 문자, 공백, `번지`, 동·층·호 앞의 `제`, 주소 뒤 괄호 안의 참고 표기
  - 시·도의 약칭(`서울`, `서울시`, `충북` 등)과 옛 이름(`강원도`, `전라북도`)은 현재 정식 이름으로 바꾼다.
  - 지하 표기: `지하1층`·`지1층`·`B1층`·`지층`은 같은 층, `비01호`·`B01호`·`지하01호`는 같은 호로 본다.
  - 건물 이름은 비교하지 않는다.
- R8. 주소 체계는 괄호 밖의 글로 정한다. 동·리·가와 번지가 있으면 지번, 도로명(`로`·`길`)과 건물번호가 있으면 도로명이다. 둘 다 있거나 둘 다 없으면 체계를 식별할 수 없다.
  - 계약서 주소가 지번이면 등기부의 `property_address`, 도로명이면 `road_address`와 비교한다. 같은 체계끼리만 비교하며 서로 변환하지 않는다.
  - 동·층·호는 어느 경우든 `property_address`와 비교한다. `road_address`에는 동·호가 없기 때문이다. 따라서 두 문서의 `property_address`가 보류면 이 규칙도 보류다.
  - `road_address`의 값이 없거나 미확인인 것은 계약서가 도로명일 때만 보류 사유이며 `ROAD_ADDRESS_UNAVAILABLE`이다.
  - `property_address`에 도로명이, 비교할 `road_address`에 지번이 적혀 있으면 `ADDRESS_TYPE_MISMATCH`로 보류한다.
- R9. 요소는 다음처럼 비교한다.
  - 시·도, 시·군·구, 읍·면은 한쪽에만 있으면 누락이다. `성남시 분당구`와 `분당구`처럼 한쪽이 다른 쪽의 일부여도 누락이다. 양쪽에 모두 없으면 비교하지 않는다. 단, 시·도는 양쪽에 없어도 누락이다.
  - 산 여부, 지하 여부, 부번은 한쪽에만 있으면 누락이 아니라 다른 값이다. `산 12`와 `12`, `12`와 `12-3`은 다르다.
- R10. 동·층·호의 비교는 등기부의 건물 종류에 따른다. 동·층·호가 없다는 이유로 단독주택이나 다가구주택이라고 추정하지 않는다.
  - 건물 종류는 등기부 `property_address.source_text`에 남은 부동산 표시로만 정한다. `[건물]`만 있으면 일반 건물, `[집합건물]`만 있으면 집합건물이고, 표시가 없거나 둘 다 있으면 알 수 없음이다. 대괄호 안의 공백은 무시한다.
  - 양쪽에 모두 있는 동·층·호는 건물 종류와 관계없이 비교하고, 다르면 불일치다.
  - 일반 건물: 한쪽에만 있거나 양쪽에 없는 동·층·호로 보류하지 않는다. 한쪽에만 있는 것이 있으면 `ADDRESS_MATCH_NO_UNIT`으로 두고, 그 위치는 비교하지 못했다고 적는다.
  - 집합건물과 알 수 없음: 호가 양쪽에 모두 있어야 하고, 동은 한쪽에만 있으면 누락이다. 누락이면 `UNIT_MISSING`이며, 사유에 동·호가 빠졌거나 건물 종류를 확인할 수 없어 정확한 위치를 비교할 수 없다고 적는다. 층이 한쪽에만 있는 것은 누락이 아니다.
- R11. 결과는 다음 순서로 먼저 해당하는 하나다. 비교할 수 없으면 `점검 보류`이고, 같은 체계의 요소가 실제로 다를 때만 `확인 필요`다.
  1. 두 문서의 `property_address` 중 하나라도 보류: R2의 공통 코드
  2. 비교에 쓰는 주소의 체계를 식별할 수 없거나, 소재지번이 둘 이상이거나, `외 N필지`가 있음: `ADDRESS_UNPARSABLE`
  3. 비교할 `road_address`가 없거나 미확인: `ROAD_ADDRESS_UNAVAILABLE`
  4. 주소 체계가 필드와 다름: `ADDRESS_TYPE_MISMATCH`
  5. 지번·도로명 요소가 다름: `ADDRESS_MISMATCH`
  6. 동·층·호가 다름: `UNIT_MISMATCH`
  7. 지번·도로명 요소의 누락: `ADDRESS_INCOMPLETE`
  8. 동·호의 누락: `UNIT_MISSING`
  9. `ADDRESS_MATCH_NO_UNIT` 또는 `ADDRESS_MATCH`

**임대인과 소유자 (`OWNER`)**
- R12. 이름에서 전각 문자와 공백을 통일하고 `주식회사`, `(주)`, `㈜`를 같은 표기로 본다. 나머지 글자가 모두 같아야 같은 이름이다. 이름이 같다는 것은 동일인이라는 뜻이 아니며, `OWNER_MATCH`의 사유에도 그렇게 적는다.
  - 동명이인: 이름이 같은 임대인과 소유자가 모두 있고, 그중 한쪽이라도 2명 이상인 경우다. 이름이 보류인 사람도 현재 값이 같으면 인원수에 넣는다. 인원수가 양쪽에서 같아도 누가 누구인지 정하지 않는다.
- R13. `landlords`가 빈 목록이거나 `owners`가 보류면 Signal을 1개만 낸다. 대상 경로는 `contract.landlords` 또는 `registry.owners`이고, 둘 다면 앞의 것이다.
- R14. 임대인마다 Signal을 1개 낸다. 위에서부터 먼저 해당하는 것을 쓴다.
  - 임대인의 이름이 보류: R2의 공통 코드
  - 동명이인(R12): `NAME_AMBIGUOUS`
  - 이름이 같은 확인된 소유자가 1명 있음: `OWNER_MATCH`
  - 이름이 같은 확인된 소유자가 없고 이름이 보류인 소유자가 있음: `NAME_UNCONFIRMED`
  - 그 밖: `LANDLORD_NOT_OWNER`
- R15. 임대인과 이름이 같지 않은 소유자마다 Signal을 1개 낸다. 이름이 확인된 소유자와 이름이 같은 확인된 임대인이 있으면 R14가 다루므로 내지 않는다. 동명이인도 같다.
  - 소유자의 이름이 보류: R2의 공통 코드
  - 이름이 보류인 임대인이 있음: `NAME_UNCONFIRMED`
  - 그 밖: `OWNER_NOT_IN_CONTRACT`. 사유에 공동 소유자의 동의나 위임을 확인하라고 적는다.

**신원 비교 (`IDENTITY`)**
- R16. 임대인마다 `identity_matches`의 결과로 Signal을 1개 낸다. `일치`는 `IDENTITY_MATCH`, `불일치`는 `IDENTITY_MISMATCH`, `확인 불가`는 `IDENTITY_UNAVAILABLE`이다.
  - 그 임대인이나 비교한 소유자의 이름이 보류면 결과와 관계없이 R2의 공통 코드로 보류한다. 아래의 동명이인보다 먼저 적용한다.
  - 그 임대인이 동명이인(R12)이면 결과와 관계없이 `NAME_AMBIGUOUS`다. DOC-03의 R3은 추출할 때 동명이인을 `확인 불가`로 두지만, 그 뒤 사용자가 같은 이름의 사람을 추가하면 기존 `일치`나 `불일치`가 유지되기 때문이다.
  - `일치`의 사유에는 참고 신호이며 본인 확인이 아니라고 적는다.
  - `landlords`가 빈 목록이면 `contract.landlords`를 대상으로 `FIELD_MISSING` 1개를 낸다.

**권리 (`GAPGU_RIGHT`, `MORTGAGE`, `EULGU_RIGHT`)**
- R17. 각각 `gapgu_restrictions`, `mortgages`, `eulgu_restrictions`를 권리마다 따로 판정한다.
  - `status`가 보류(`UNKNOWN` 포함): R2의 공통 코드
  - 확인된 `ACTIVE`: 종류와 관계없이 `RIGHT_ACTIVE`. 목록이 미확인이어도 같다. 목록이 확인됐고 `partially_cancelled=true`일 때만 일부 말소됐다고 사유에 덧붙인다.
  - 확인된 `CANCELLED`: 판정에서 빼고 Signal을 내지 않는다. 경로를 `cancelled_rights`에 담는다. 목록이 미확인이면 상태만 확인된 것이며, 목록의 보류 Signal(R18)이 함께 나온다.
- R18. 목록의 Signal은 권리마다의 Signal보다 앞에 둔다. 대상 경로는 목록이다.
  - 목록이 보류: R2의 공통 코드. 사유에 빠진 권리가 있을 수 있다고 적는다. 안에 있는 권리는 R17로 계속 판정한다.
  - 목록이 확인됐고 R17의 Signal이 하나도 없음: `NO_ACTIVE_RIGHT`. 빈 목록과 모두 말소된 목록이 해당한다.
  - 그 밖에는 목록의 Signal을 내지 않는다.
- R19. 권리마다의 Signal은 확인된 정보와 미확인 정보를 `evidence`에서 구분한다.
  - `evidence`에는 `status`, `kind`, `rank_number`, `partially_cancelled`를 이 순서로 담고, 근저당권과 금액이 있는 저당권은 `max_claim_amount`를 더한다. `status`와 `max_claim_amount`의 `confirmed`는 각 필드, 나머지는 목록의 확인을 따른다(4장). 뒤의 셋은 `source_text`가 `None`이다.
  - `RIGHT_ACTIVE`의 `evidence`에 `confirmed=false`인 것이 있으면, 권리의 일부 정보가 아직 확인되지 않았다고 사유에 덧붙인다.
  - `reason`에는 권리 종류와 순위번호를 적지 않는다.
  - 채권최고액은 상태를 정하는 데 쓰지 않는다.

**발급일 (`ISSUED_DATE`, Signal 1개)**
- R20. 확인된 `issued_date`가 분석일과 같으면 `REGISTRY_ISSUED_TODAY`, 이전이면 `REGISTRY_OUTDATED`, 이후면 `ISSUED_DATE_IN_FUTURE`다.
  - `REGISTRY_OUTDATED`의 사유에는 당일 기준이 법으로 정한 기준이 아니라 이 서비스의 보수적인 점검 기준이라고 적는다.
  - 보류를 포함한 모든 `ISSUED_DATE` 사유에 "발급일이 최신이어도 현재 권리관계를 보장하지 않습니다. 계약 체결 직전과 잔금 지급 직전에 등기부를 다시 열람하세요."를 넣는다.
  - 오래된 등기부도 거부하지 않는다.
- R21. `analysis_date`는 항상 분석일이다. `issued_date`는 등기부의 현재 값이고, 등기부가 없으면 `None`이다. `elapsed_days`는 분석일에서 발급일을 뺀 일수이며 당일은 0이다. 발급일이 없거나, 미확인이거나, 미래 날짜면 `None`이다.

## 6. 예외/실패 처리
새 예외 클래스를 만들지 않는다.

| 번호 | 상황 | 처리 |
|---|---|---|
| E1 | 계약서나 등기부가 없음 | R3에 따라 `점검 보류` |
| E2 | 임대인이 빈 목록이거나 소유자 목록이 `None` | R13, R16에 따라 `점검 보류` |
| E3 | 주소 체계를 식별할 수 없거나 필드와 다름, 또는 소재지번이 둘 이상 | `ADDRESS_UNPARSABLE` 또는 `ADDRESS_TYPE_MISMATCH`. 예외를 내지 않는다 |
| E4 | 권리 목록이 `None` | `FIELD_MISSING`. 권리 없음으로 보지 않는다 |
| E5 | 발급일이 분석일보다 뒤 | `ISSUED_DATE_IN_FUTURE`. `elapsed_days`는 `None` |
| E6 | `now`에 시간대가 없음 | 호출하는 코드의 오류이므로 `ValueError`를 낸다 |
| E7 | 등기부의 건물 종류를 알 수 없음 | 호를 비교할 수 없으면 `UNIT_MISSING`(R10). 단독·다가구로 추정하지 않는다 |

## 7. 수용 기준
모두 가상 문서로 검증한다. 따로 적지 않으면 모든 필드가 확인됐고, 임대인과 소유자는 "김철수" 1명, 신원 비교는 `일치`, 세 권리 목록은 빈 목록, 발급일은 분석일과 같고, 등기부의 `property_address`는 "서울특별시 강남구 가상동 12-3 가상빌라 제2층 제202호", `road_address`는 "서울특별시 강남구 가상로 12"다. 등기부 `property_address.source_text`는 "[집합건물]"로 시작한다. 이를 '기준 문서'라고 한다.

- **AC1** (R1, R12, R14, R16, R18, R20): Given 계약서 주소가 "서울특별시 강남구 가상동 12-3 202호"인 기준 문서, When 대조하면, Then Signal은 7개이고 모두 `신호 없음`이며, 순서는 R1과 같고 `reason_code`는 차례로 `ADDRESS_MATCH`, `OWNER_MATCH`, `IDENTITY_MATCH`, `NO_ACTIVE_RIGHT` 3개, `REGISTRY_ISSUED_TODAY`다. `cancelled_rights`는 빈 목록이고 `analysis_date`와 `issued_date`는 분석일, `elapsed_days`는 0이다. `OWNER_MATCH`의 사유에 동일인이라는 뜻이 아니라는 말이 있다.
- **AC2** (R1~R21): Given 예상 결과를 라벨로 적은 가상 계약서와 등기부 10쌍 이상(정상, 주소 불일치, 호수 불일치, 소유자 불일치, 빠진 공유자, 신원 불일치, 유효한 갑구 제한, 유효한 근저당권, 유효한 전세권, 오래된 등기부, 일반 건물을 각각 포함), When 구조화(ANL-01, ANL-02), 신원 비교, 모든 값의 확인, 분석 준비 함수를 거쳐 대조하면, Then 모든 쌍의 `signal_id`, `status`, `reason_code`가 라벨과 100% 같다.
- **AC3** (R6, R7): Given 계약서 주소가 "서울 강남구 가상동 12-3번지 2층 202호", "서울시강남구 가상동 12-3 가상빌라 제202호", 전각 숫자를 쓴 "서울특별시 강남구 가상동 １２-３ 202호", When 각각 대조하면, Then 모두 `ADDRESS_MATCH`이고 `evidence`의 값은 입력한 글자 그대로다. 등기부가 "강원특별자치도", 계약서가 "강원도"로 시작하고 나머지가 같아도 `ADDRESS_MATCH`다. 등기부 "제지하1층 제비01호"와 계약서 "B1층 B01호"도 같다.
- **AC4** (R6, R9, R11): Given 계약서 주소가 기준 문서와 시·도, 구, 동, 본번, 부번 중 하나만 다르거나, "산 12-3"이거나, 부번 없는 "12"임, When 각각 대조하면, Then 모두 `확인 필요`, `ADDRESS_MISMATCH`다. 도로명이 "가상로"와 "가산로"처럼 한 글자만 다르거나 "지하 12"와 "12"여도 같다.
- **AC5** (R8, R10, R11): Given 계약서 주소가 "서울특별시 강남구 가상로 12, 202호 (가상동, 가상빌라)", When 대조하면, Then `ADDRESS_MATCH`이고 `evidence`에 계약서 주소와 등기부의 두 주소가 모두 있다. 호수가 "203호"면 `UNIT_MISMATCH`다. `road_address`가 `None`이거나 미확인이면 `점검 보류`, `ROAD_ADDRESS_UNAVAILABLE`이다. 계약서가 지번이면 `road_address`가 미확인이어도 `ADDRESS_MATCH`다.
- **AC6** (R10): Given 등기부 주소가 "서울특별시 강남구 가상동 12-3"이고 원문이 "[건물]"로 시작함, When 계약서가 같은 주소이거나 뒤에 "202호"가 있으면, Then 차례로 `ADDRESS_MATCH`, `ADDRESS_MATCH_NO_UNIT`이고 모두 `신호 없음`이며, 뒤의 사유에 그 위치를 비교하지 못했다는 말이 있다. 등기부가 "가동", 계약서가 "나동"이면 일반 건물이어도 `UNIT_MISMATCH`다.
- **AC7** (R4, R8, R9, R11, E3): Given 계약서 주소가 시·도를 뺀 "강남구 가상동 12-3 202호", "협의", "서울특별시 강남구 가상동 12-3, 12-4 202호", "서울특별시 강남구 가상동 12-3 외 2필지 202호", "서울특별시 강남구 가상로 12 가상동 12-3 202호", When 각각 대조하면, Then 차례로 `ADDRESS_INCOMPLETE`, `ADDRESS_UNPARSABLE` 4개이고 모두 `점검 보류`이며 예외가 없다. 시·도가 없고 번지도 다르면 `ADDRESS_MISMATCH`다. 등기부가 "성남시 분당구", 계약서가 "분당구"면 `ADDRESS_INCOMPLETE`다. 불일치와 비교 불가의 `reason`은 서로 다르다.
- **AC8** (R12, R14, R15): Given 임대인 "이영희"와 소유자 "김철수", When 대조하면, Then 임대인은 `LANDLORD_NOT_OWNER`, 소유자는 `OWNER_NOT_IN_CONTRACT`이고 모두 `확인 필요`다. 임대인이 "김철수", 소유자가 "김철수"와 "이영희"면 `OWNER` Signal은 2개이고 차례로 `OWNER_MATCH`, `OWNER_NOT_IN_CONTRACT`이며, 뒤의 사유에 "동의"와 "위임"이 있다. "주식회사 가상"과 "㈜가상", "김 철 수"와 "김철수"는 `OWNER_MATCH`다.
- **AC9** (R12, R14, R15): Given "김철수"인 임대인과 소유자가 1명과 2명, 2명과 1명, 2명과 2명, When 각각 대조하면, Then `OWNER` Signal은 임대인마다 1개씩이고 모두 `점검 보류`, `NAME_AMBIGUOUS`다. 소유자 2명 중 1명의 이름이 미확인이어도 값이 "김철수"면 임대인은 `NAME_AMBIGUOUS`다. 임대인 "김철수" 2명과 소유자 "이영희" 1명이면 임대인은 모두 `LANDLORD_NOT_OWNER`다. Given 임대인 "박민수"와 소유자 2명 중 1명의 이름이 미확인, Then 임대인은 `NAME_UNCONFIRMED`, 미확인 소유자는 `FIELD_UNCONFIRMED`, 다른 소유자는 `OWNER_NOT_IN_CONTRACT`다. 임대인의 이름이 미확인이면 임대인은 `FIELD_UNCONFIRMED`, 소유자는 `NAME_UNCONFIRMED`다.
- **AC10** (R13, E2): Given `landlords`가 빈 목록, `owners`가 `None`, `owners`가 미확인, When 각각 대조하면, Then `OWNER` Signal은 1개이고 차례로 `contract.landlords`의 `FIELD_MISSING`, `registry.owners`의 `FIELD_MISSING`, `registry.owners`의 `FIELD_UNCONFIRMED`다.
- **AC11** (R16, E2): Given 임대인 3명의 신원 비교 결과가 `일치`, `불일치`, `확인 불가`, When 대조하면, Then `IDENTITY` Signal은 차례로 `신호 없음`(`IDENTITY_MATCH`), `확인 필요`(`IDENTITY_MISMATCH`), `점검 보류`(`IDENTITY_UNAVAILABLE`)이고 첫째의 사유에 본인 확인이 아니라는 말이 있다. `불일치`인 임대인이나 비교한 소유자의 이름이 미확인이면 `FIELD_UNCONFIRMED`다. `landlords`가 빈 목록이면 `FIELD_MISSING` 1개다.
- **AC12** (R2, R17, R18): Given 확인된 목록에 확인된 `ACTIVE`, `UNKNOWN`, 확인된 `CANCELLED`, 미확인 `CANCELLED`인 근저당권이 차례로 있음, When 대조하면, Then `MORTGAGE` Signal은 3개이고 차례로 `RIGHT_ACTIVE`, `FIELD_UNKNOWN`, `FIELD_UNCONFIRMED`다. `cancelled_rights`에는 셋째의 경로만 있다. 갑구 제한과 을구 권리도 같다.
- **AC13** (R17): Given `Restriction.kind`와 `Mortgage.kind`의 모든 종류가 확인된 `ACTIVE`로 하나씩 있음, When 대조하면, Then 모두 `확인 필요`, `RIGHT_ACTIVE`다. `partially_cancelled=true`인 권리의 사유에만 일부 말소가 적혀 있다.
- **AC14** (R18, E4): Given 권리 목록이 `None`, 미확인 빈 목록, 확인된 빈 목록, 확인된 `CANCELLED`만 있는 확인된 목록, When 각각 대조하면, Then 목록의 Signal은 차례로 `FIELD_MISSING`, `FIELD_UNCONFIRMED`, `NO_ACTIVE_RIGHT`, `NO_ACTIVE_RIGHT`다. 미확인 목록에 확인된 `ACTIVE`가 있으면 목록의 `FIELD_UNCONFIRMED`와 권리의 `RIGHT_ACTIVE`가 차례로 모두 있고, 앞의 사유에 빠진 권리가 있을 수 있다는 말이 있다.
- **AC15** (R19): Given 확인된 목록에 있는 확인된 `ACTIVE` 근저당권의 채권최고액이 확인됨, 미확인, `None`, When 대조하면, Then 모두 `RIGHT_ACTIVE`이고 `max_claim_amount`의 `confirmed`는 차례로 `true`, `false`, `false`다. 뒤의 둘에만 일부 정보가 확인되지 않았다는 말이 사유에 있다. 채권최고액이 없는 저당권에는 `max_claim_amount`의 `evidence`와 그 말이 없다.
- **AC16** (R20, R21, E5): Given 분석일이 2026-12-28이고 발급일이 2026-12-28, 2026-12-27, 2026-12-29, `None`, 미확인, When 각각 대조하면, Then 차례로 `REGISTRY_ISSUED_TODAY`, `REGISTRY_OUTDATED`, `ISSUED_DATE_IN_FUTURE`, `FIELD_MISSING`, `FIELD_UNCONFIRMED`다. 다섯 사유에 모두 R20의 재열람 안내가 있고, 둘째에는 이 서비스의 기준이라는 말이 있다. `elapsed_days`는 차례로 0, 1, `None`, `None`, `None`이고, `issued_date`는 넷째만 `None`이다. `analysis_date`는 모두 2026-12-28이다.
- **AC17** (3장, R20, R21, E6): Given 발급일이 2026-12-28이고 `now`가 UTC 2026-12-28 14:59와 15:00, When 각각 대조하면, Then 앞은 `REGISTRY_ISSUED_TODAY`, 뒤는 `REGISTRY_OUTDATED`이며 `elapsed_days`는 0과 1이다. 시간대가 없는 `now`는 `ValueError`다.
- **AC18** (R1, R20): Given 발급일만 당일, 1년 전, `None`으로 다른 세 입력, When 각각 대조하면, Then `ISSUED_DATE`를 뺀 모든 Signal이 서로 같다.
- **AC19** (R3, R21, E1): Given 확인된 `ACTIVE` 근저당권 1개가 있는 등기부만 있음, When 대조하면, Then `ADDRESS`, `OWNER`, `IDENTITY`는 대상이 `contract`인 `DOCUMENT_MISSING` 1개씩이고, `MORTGAGE`는 `RIGHT_ACTIVE`, `ISSUED_DATE`는 `REGISTRY_ISSUED_TODAY`다. 계약서만 있으면 7개 규칙이 모두 대상이 `registry`인 `DOCUMENT_MISSING` 1개씩이고, `analysis_date`는 분석일, `issued_date`와 `elapsed_days`는 `None`이다.
- **AC20** (R2): Given `pending_fields`에 `contract.deposit`과 `contract.start_date`만 있음, When 대조하면, Then `pending_fields`가 비어 있을 때와 결과가 같다. 두 문서의 `property_address`가 하나는 `missing`, 하나는 `unconfirmed`면 `ADDRESS`는 `FIELD_MISSING`이다.
- **AC21** (R4): Given 4장의 모든 `reason_code`가 나오도록 만든 입력, When 대조하면, Then 어떤 `reason`에도 "안전", "확률", "점수", "사기"와 입력한 이름, 주소, 금액, 날짜가 없다. 각 상태에 나온 `reason_code`는 4장의 표와 같다.
- **AC22** (R1, R5): Given 임대인, 소유자, 권리가 각각 여러 개인 입력, When 네트워크를 막고 두 번 대조하면, Then 두 결과가 같고 `signal_id`가 겹치지 않으며 `data`가 바뀌지 않는다. 로그와 콘솔에 입력값이 없고 새 파일이 생기지 않으며 DB 세션을 열지 않는다. 표식 문자열을 넣어 `Signal`과 `SignalEvidence`의 검증 오류를 내도 메시지에 그 문자열이 없다.
- **AC23** (R10, E7): Given 등기부 주소가 "서울특별시 강남구 가상동 12-3"이고 원문이 "[집합건물]"로 시작함, 표시가 없음, `None`, "[건물]"과 "[집합건물]"이 모두 있음, When 계약서에 "202호"가 있거나 없는 경우를 각각 대조하면, Then 모두 `점검 보류`, `UNIT_MISSING`이다. 등기부 주소에 "제202호"가 있고 표시가 없으면, 계약서가 "202호"일 때 `ADDRESS_MATCH`, 호수가 없을 때 `UNIT_MISSING`이다.
- **AC24** (R10): Given 기준 문서, When 계약서에 호수가 없으면, Then `UNIT_MISSING`이다. 등기부가 "101동 제202호"인데 계약서가 "202호"거나, 등기부가 "제202호"인데 계약서가 "101동 202호"여도 같다. 계약서가 "3층 202호"면 `UNIT_MISMATCH`, 층 없이 "202호"면 `ADDRESS_MATCH`다.
- **AC25** (R8, R11, E3): Given 도로명이 적힌 등기부 `property_address`와 지번 계약서, 지번이 적힌 `road_address`와 도로명 계약서, When 각각 대조하면, Then 모두 `점검 보류`, `ADDRESS_TYPE_MISMATCH`이고 번지나 건물번호가 달라도 `확인 필요`가 아니다. 쓰지 않는 `road_address`에 지번이 적혀 있어도 계약서가 지번이면 `ADDRESS_MATCH`다.
- **AC26** (R12, R16): Given `일치`인 임대인 "김철수"가 있고, 사용자가 이름이 "김철수"인 임대인이나 소유자를 추가해 분석 준비 함수를 거침, When 대조하면, Then 이름이 "김철수"인 임대인의 `OWNER`와 `IDENTITY`는 모두 `NAME_AMBIGUOUS`다. 기존 결과가 `불일치`여도 같다. 추가한 사람의 이름이 미확인이면 확인된 임대인은 `NAME_AMBIGUOUS`, 미확인 임대인은 `FIELD_UNCONFIRMED`다.
- **AC27** (R17~R19): Given 미확인 목록에 확인된 `ACTIVE`이고 일부 말소인 근저당권과 확인된 `CANCELLED`인 근저당권이 있음, When 대조하면, Then Signal은 목록의 `FIELD_UNCONFIRMED`와 앞 권리의 `RIGHT_ACTIVE`이고, 뒤 권리는 `cancelled_rights`에만 있다. `RIGHT_ACTIVE`의 `evidence`에서 `status`는 `confirmed=true`, `kind`, `rank_number`, `partially_cancelled`는 `false`이며, 사유에 일부 말소라는 말이 없고 일부 정보가 확인되지 않았다는 말이 있다. 목록을 확인하면 넷 모두 `true`이고 일부 말소라는 말이 있다.

## 8. 결정 기록
**전제**
- `신호 없음`은 이 규칙에서 차이를 찾지 못했다는 뜻이며 계약이 안전하다는 뜻이 아니다. `확인 필요`도 전세사기라는 뜻이 아니다. 이 안내와 면책 문구는 RPT-01이 붙인다.
- 입력은 DOC-03의 분석 준비 함수가 정리한 값이다. 서명, 개수, 길이는 다시 검사하지 않는다.
- 계약서의 `landlords`에는 목록 단위의 확인이 없다(ANL-01). 추출에서 임대인이 빠지면 그 사람이 `OWNER_NOT_IN_CONTRACT`로 잘못 나올 수 있고, 사용자가 DOC-03에서 추가해 바로잡는다.
- 건물 종류를 담는 필드는 ANL-02에 없지만, ANL-02의 R4가 부동산 표시에서 주소를 찾으면 그 줄이 `[집합건물]`·`[건물]`까지 `property_address.source_text`에 남는다. DOC-03에서 값을 고쳐도 원문은 그대로다(2026-12-28 코드와 가상 등기부로 확인). 그래서 선행 기능의 모델은 바꾸지 않으며, 이 전제는 AC2가 실제 구조화 결과로 검사한다.
- 부동산 표시가 없어 표제부에서 주소를 만들었거나 사용자가 주소를 처음부터 입력한 등기부는 건물 종류를 알 수 없다. 일반 건물이어도 등기부에 호가 없으면 `UNIT_MISSING`이 되며, 화면에는 종류를 정하는 입력이 없어 사용자가 이 보류를 풀 수 없다. 풀 수 있게 하려면 ANL-02의 모델과 DOC-03의 화면, 승인 서명 대상을 바꿔야 하므로 이 명세에서는 다루지 않는다.
- R7에 적은 것 외에 행정구역 개편으로 이름이 바뀐 지역은 다른 주소로 보고 `확인 필요`가 된다.
- 근저당권자 등의 이름은 추출하지 않으므로 권리가 임대인과 관련 있는지는 판단하지 않는다.
- `evidence`에는 이름과 주소가 있다. RPT-01은 화면 세션에만 두고, LAW-03은 외부로 보내기 전에 `evidence`를 뺀다.

**결정**
| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 규칙 범위 | 주소, 임대인·소유자, 신원 비교, 권리 3종, 발급일 | 다른 명세가 ANL-03에 맡긴 일을 모두 다룬다 | 사용자 답변 |
| 확률과 점수 | 제공하지 않음. 집계와 표시는 RPT-01이 맡고 개수를 위험도로 해석하지 않음 | 라벨 데이터가 없고 기존 원칙과 맞춘다 | 사용자 답변 |
| 판정 단위 | 권리와 사람마다 따로 | 확인된 위험이 다른 항목의 보류에 가려지지 않는다 | 사용자 답변 |
| 말소된 권리 | 판정에서 제외하고 이력으로만 전달 | 현재의 권리가 아니다 | 사용자 답변 |
| `UNKNOWN`과 미확인 | 관련 Signal만 `점검 보류` | 추측하지 않으면서 다른 점검은 계속한다 | 사용자 답변 |
| 주소 비교 | 같은 체계끼리 요소별로 비교. 유사도와 외부 API는 쓰지 않음 | 비슷한 다른 주소를 같다고 하지 않는다 | 사용자 답변 |
| 주소의 표기와 사유 | 표기 차이만 통일하고 원문 보존, 산·본번·부번 구분, 불일치와 비교 불가의 사유 구분 | 사용자가 무엇을 확인할지 알 수 있다 | 사용자 답변 |
| 동·호 누락 | 일반 건물로 확인된 때만 보류하지 않음. 집합건물과 종류를 알 수 없는 건물은 보류 | 호수가 없다는 이유로 건물 종류를 추정하지 않는다 | 사용자 답변 |
| 건물 종류의 근거 | `property_address`의 원문에 남은 부동산 표시 | 선행 기능의 모델을 바꾸지 않고 확인할 수 있다 | 가정 |
| 주소 체계가 다름 | `점검 보류`. `ADDRESS_TYPE_MISMATCH` 하나만 추가 | 비교할 수 없는 것을 불일치로 알리지 않는다. 기존 코드로는 이 사유를 설명할 수 없다 | 사용자 답변 |
| 빠진 공유자 | `확인 필요` | 지분을 모르는 상태에서 문제없다고 표시하지 않는다 | 사용자 답변 |
| 발급일 기준 | 분석일 당일. 서비스 자체 기준으로 명시 | 권리관계는 하루 만에도 바뀔 수 있다 | 사용자 답변 |
| 발급일과 다른 규칙 | 독립 수행, 오래된 등기부 허용, 항상 재열람 권고 | 발급일만으로 위험을 단정하지 않는다 | 사용자 답변 |
| ★가 아닌 필드 | 도로명주소와 발급일도 판정에 직접 쓸 때는 확인 필요 | 잘못 읽은 값으로 `신호 없음`이 나오지 않게 한다 | 가정 |
| 동·층·호의 기준 | 등기부의 `property_address` | 도로명주소에는 동·호가 없다 | 가정 |
| 둘 이상의 소재지번 | 보류 | 어느 번지와 비교할지 확정할 수 없다 | 가정 |
| 동명이인 | 인원수가 같아도 보류. 신원 비교도 함께 보류 | 이름만으로 누가 누구인지 정할 수 없다 | 사용자 답변 |
| 상대 문서에 없는 같은 이름 | 여러 명이어도 `확인 필요` | 대응할 사람이 없다는 사실은 분명하다 | 가정 |
| 미래 발급일 | 보류 | 값이나 시각이 잘못된 것이라 판정할 수 없다 | 가정 |
| 채권최고액 | 상태 판정에 쓰지 않고, 미확인이면 `confirmed=false`로 담음 | 유효한 근저당권은 금액과 관계없이 확인해야 한다 | 가정 |
| 확인 여부의 구분 | `SignalEvidence.confirmed` | 미확인 정보를 확인된 사실처럼 표시하지 않는다 | 사용자 답변 |
| 발급일 정보 | 분석 기준일, 발급일, 경과 일수를 결과에 담음 | RPT-01이 다시 계산하지 않고 표시한다 | 사용자 답변 |
| 미확인·미래 발급일의 값 | `issued_date`에 그대로 담고 경과 일수만 `None` | 사용자가 무엇을 고칠지 볼 수 있다 | 가정 |
| 유효한 권리 | 종류와 관계없이 `확인 필요` | 종류별 위험도를 정할 근거가 없다 | 가정 |
| `reason`의 내용 | 정해진 문구. 값은 `evidence`에만 | 개인정보를 빼고 다른 기능에 넘기기 쉽다 | 가정 |
| 근거 조문 | `Signal`에 넣지 않고 ANL-04가 필요할 때 추가 | 이 기능의 규칙은 문서 사이의 사실만 비교한다 | 가정 |
