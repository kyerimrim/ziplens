# DOC-01 업로드·텍스트 추출

> 상태: 승인 | 우선순위: [필수] | 의존: - | 수정일: 2026-12-24

## 1. 목적
임차인이 올린 계약서 또는 등기사항증명서 파일에서 페이지별 텍스트를 추출한다. 결과는 마스킹(DOC-02)과 구조화(ANL-01, ANL-02)의 입력으로 쓴다.

## 2. 범위 제외
- HTTP API와 업로드 화면 (DOC-03의 `/extract`와 화면이 담당)
- 개인정보 탐지·마스킹 (DOC-02)
- 항목 구조화 (ANL-01, ANL-02)
- 계약서인지 등기부인지 자동 판별 (호출하는 쪽이 문서별로 나누어 호출)
- OpenCV 전처리(기울기, 잡음, 대비 보정)
- Claude vision OCR, OCR 정확도(CER) 비교 실험
- HEIC 등 PDF·JPEG·PNG가 아닌 형식

## 3. 입력
문서 1건마다 서비스 함수를 한 번 호출한다.

| 이름 | 타입 | 필수 | 설명·제약 |
|---|---|---|---|
| `files` | `list[bytes]` | 예 | 파일 내용을 페이지 순서대로 담은 목록. PDF·JPEG·PNG를 섞을 수 있다. 파일당 10MB(10 × 1024 × 1024바이트) 이하, 합계 20페이지 이하. 이미지 1장은 1페이지로 센다. |

## 4. 출력
`ExtractedDocument`

| 필드 | 타입 | 설명 |
|---|---|---|
| `pages` | `list[PageText]` | 페이지 순서대로 1개 이상 |

`PageText`

| 필드 | 타입 | 설명 |
|---|---|---|
| `page_number` | `int` | 문서 전체에서 1부터 이어지는 번호 |
| `text` | `str` | 추출한 텍스트. 읽지 못했으면 빈 문자열 |
| `method` | `Literal["text", "ocr"]` | `text`: PDF 텍스트 레이어, `ocr`: OCR. 읽지 못한 페이지는 `ocr` |
| `readable` | `bool` | 읽지 못한 페이지면 `false` |

## 5. 처리 규칙
- R1. PDF와 이미지를 섞어 받고, 파일 순서와 파일 안의 페이지 순서대로 `page_number`를 1부터 이어서 붙인다.
- R2. 파일 형식은 파일 이름이 아니라 내용으로 판별한다.
- R3. 모든 파일의 형식, 손상, 암호, 크기, 페이지 수를 먼저 검사한다. 하나라도 어긋나면 OCR을 실행하지 않고 문서 전체를 거부한다.
- R4. PDF는 페이지마다 판단한다. 텍스트 레이어에서 공백을 뺀 글자가 30자 이상이면 그 텍스트를 쓰고 OCR을 하지 않는다(`method="text"`).
- R5. 30자 미만인 PDF 페이지는 200 DPI 이미지로 바꿔 OCR하고, 이미지 파일은 바로 OCR한다(`method="ocr"`).
- R6. OCR 전에 이미지의 EXIF 회전 정보를 적용한다. 긴 변이 4000px을 넘으면 비율을 유지해 4000px로 줄인다. PDF에서 바꾼 이미지도 긴 변이 4000px을 넘지 않게 한다.
- R7. OCR로 글자를 얻지 못했지만 텍스트 레이어에 공백이 아닌 글자가 1자 이상 있으면 그 텍스트를 쓴다(`method="text"`, `readable=true`).
- R8. R7까지 적용해도 공백이 아닌 글자가 없으면 `text=""`, `method="ocr"`, `readable=false`로 표시하고 다음 페이지를 계속 처리한다.
- R9. 원본, 변환한 이미지, 추출 텍스트를 디스크나 DB에 쓰지 않는다. 로그와 예외 메시지에 문서 내용을 남기지 않는다.

## 6. 예외/실패 처리
예외는 모두 `backend/core/exceptions.py`의 `AppException` 하위 클래스다. `{n}`은 1부터 세는 파일 순서다.

| 예외 클래스 | HTTP | `code` | 대상 | 구분 |
|---|---|---|---|---|
| `BadRequestException` | 400 | `BAD_REQUEST` | E1 | 기존 |
| `UnsupportedFileException` | 415 | `UNSUPPORTED_FILE` | E2 | 신규 |
| `FileTooLargeException` | 413 | `FILE_TOO_LARGE` | E5, E6 | 신규 |
| `UnreadableDocumentException` | 422 | `UNREADABLE_DOCUMENT` | E3, E4, E9 | 신규 |
| `ServiceUnavailableException` | 503 | `SERVICE_UNAVAILABLE` | E10 | 기존 |

| 번호 | 상황 | 처리 |
|---|---|---|
| E1 | 파일이 없음 | "파일을 1개 이상 올려 주세요." |
| E2 | PDF·JPEG·PNG가 아니거나 0바이트 | "{n}번째 파일은 지원하지 않는 형식입니다. PDF, JPG, PNG만 올릴 수 있습니다." |
| E3 | 손상되어 열 수 없음, PDF 페이지가 0개, 이미지가 1억 화소 초과 | "{n}번째 파일을 열 수 없습니다. 파일을 확인해 주세요." |
| E4 | 열 때 암호가 필요한 PDF | "{n}번째 파일에 암호가 걸려 있습니다. 암호를 해제한 뒤 다시 올려 주세요." |
| E5 | 파일 하나가 10MB 초과 | "{n}번째 파일이 10MB를 넘습니다." |
| E6 | 합계 20페이지 초과 | "문서는 20페이지까지 올릴 수 있습니다." |
| E7 | 일부 페이지에서 글자를 얻지 못함 | R7, R8을 적용하고 정상 반환 |
| E8 | 일부 페이지에서 OCR 엔진 오류 발생 | 글자를 얻지 못한 것으로 보고 R7, R8을 적용한 뒤 정상 반환. 로그에는 페이지 번호만 남김 |
| E9 | 모든 페이지가 `readable=false`이고 OCR 엔진 오류는 없음 | "문서에서 글자를 읽지 못했습니다. 더 선명한 파일을 올려 주세요." |
| E10 | 모든 페이지가 `readable=false`이고 OCR 엔진 오류가 1건 이상 | "문서 인식 기능을 일시적으로 이용할 수 없습니다." |

## 7. 수용 기준
AC1~AC17은 가짜 OCR로, AC18은 실제 OCR로 검증한다(`integration`).

- **AC1** (R4): Given 페이지마다 공백을 뺀 글자가 30자 이상인 텍스트 PDF, When 추출하면, Then 모든 페이지가 `method="text"`, `readable=true`이고 OCR 호출은 0회다.
- **AC2** (R4, R5): Given 텍스트 레이어가 30자인 페이지와 29자인 페이지로 된 PDF, When 추출하면, Then OCR은 29자인 페이지에만 1회 호출된다.
- **AC3** (R1, R5): Given 2페이지 텍스트 PDF, JPEG 1장, PNG 1장을 이 순서로 담은 목록, When 추출하면, Then `page_number`는 1, 2, 3, 4이고 각 텍스트가 올린 순서와 일치하며 3, 4페이지는 `method="ocr"`이다.
- **AC4** (R2, E2): Given 텍스트 파일 내용 또는 0바이트 내용이 2번째인 목록, When 추출하면, Then E2의 `UnsupportedFileException`이 나고 메시지에 "2번째"가 있다.
- **AC5** (R6): Given EXIF 회전값이 90도이고 저장된 크기가 가로 200px, 세로 100px인 JPEG, When 추출하면, Then OCR에 전달된 이미지는 가로 100px, 세로 200px이다.
- **AC6** (R6): Given 가로 5000px, 세로 2500px인 이미지, When 추출하면, Then OCR에 전달된 이미지는 가로 4000px, 세로 2000px이다.
- **AC7** (R5, R6): Given 200 DPI로 바꾸면 긴 변이 4000px을 넘는 크기의 스캔 PDF 페이지, When 추출하면, Then OCR에 전달된 이미지의 긴 변은 4000px 이하이다.
- **AC8** (R7, E7): Given 텍스트 레이어가 10자이고 OCR 결과가 빈 PDF 페이지, When 추출하면, Then 그 10자가 `text`에 담기고 `method="text"`, `readable=true`이다.
- **AC9** (R8, E7): Given 이미지 3장 중 2번째만 OCR 결과가 비어 있음, When 추출하면, Then 3페이지가 모두 반환되고 2페이지만 `text=""`, `method="ocr"`, `readable=false`이다.
- **AC10** (E8): Given 이미지 2장 중 1번째에서 OCR 엔진 오류가 발생함, When 추출하면, Then 1페이지는 `readable=false`, 2페이지는 `readable=true`로 반환된다.
- **AC11** (E1): Given 빈 목록, When 추출하면, Then E1의 `BadRequestException`이 난다.
- **AC12** (R3, E3): Given 정상 이미지와 손상된 PDF, 또는 정상 이미지와 1억 화소를 넘는 이미지, When 추출하면, Then E3의 `UnreadableDocumentException`이 나고 OCR 호출은 0회다.
- **AC13** (E4): Given 열 때 암호가 필요한 PDF, When 추출하면, Then E4의 `UnreadableDocumentException`이 난다.
- **AC14** (E5, E6): Given 정확히 10MB인 파일 또는 합계 20페이지, When 추출하면, Then 크기·페이지 수 예외가 나지 않는다. 10MB보다 1바이트 크면 E5, 21페이지면 E6의 `FileTooLargeException`이 난다.
- **AC15** (E9): Given 모든 페이지의 OCR 결과가 비어 있고 텍스트 레이어도 없음, When 추출하면, Then E9의 `UnreadableDocumentException`이 난다.
- **AC16** (E10): Given 모든 페이지에서 OCR 엔진 오류가 발생하고 텍스트 레이어가 없음, When 추출하면, Then E10의 `ServiceUnavailableException`이 난다.
- **AC17** (R9): Given 특정 문자열이 든 문서와, 그 문자열을 오류 메시지에 담아 실패하는 OCR, When 추출하면, Then 로그와 예외 메시지에 그 문자열이 없고 작업 폴더와 임시 폴더에 새 파일이 생기지 않는다.
- **AC18** (R5, 실제 OCR): Given "임대차계약서"와 "보증금"이 인쇄된 가상 계약서 이미지, When 실제 OCR로 추출하면, Then 공백을 뺀 `text`에 두 단어가 모두 있다.

## 8. 결정 기록
**전제**
- 추출 텍스트는 마스킹 전 원문이다. 백엔드 내부에서만 쓰고 API 응답이나 외부 LLM에 그대로 보내지 않는다.
- 화면에 보이는 판정 결과가 없으므로 상태값과 면책 문구는 적용하지 않는다.
- `readable=true`는 글자를 얻었다는 뜻이며 정확하다는 뜻이 아니다. 잘못 읽은 글자는 사용자 검토(DOC-03)에서 확인한다.

**결정**
| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| 제공 형태 | 서비스 함수만 제공 | `/extract`는 DOC-03이 담당하고, 마스킹 전 원문이 API로 나가지 않는다 | 사용자 답변 |
| 파일 구성 | PDF와 이미지를 자유롭게 섞어 받음 | 사용자가 선택 | 사용자 답변 |
| 일부 페이지 실패 | 계속 진행하고 `readable=false`로 표시 | 빠진 값은 이후 `점검 보류`로 이어진다 | 사용자 답변 |
| 이미지 전처리 | 회전·크기만 보정. 정확도를 측정한 뒤 OpenCV 전처리로 바꿀 수 있으며, 그때 명세를 먼저 고친다 | 효과를 확인하기 전에 코드를 늘리지 않는다. 바꿔도 입력·출력 모델은 그대로다 | 사용자 답변 |
| 업로드 한도 | 파일당 10MB, 합계 20페이지 | OCR 시간과 메모리를 제한한다 | 사용자 답변 |
| 예외 클래스 | 새 예외 3개를 `backend/core/exceptions.py`에 추가 | 원인을 `code`로 구분하고, 기존 예외와 한곳에서 관리한다 | 사용자 답변 |
| OCR 엔진 | PaddleOCR | ziplens.md 4장의 기본 후보다. Claude vision은 비교 대상이다 | 가정 |
| 텍스트 레이어 기준 | 페이지당 공백을 뺀 30자 | 스캔본에 섞인 쪽번호 같은 짧은 글자를 본문으로 오인하지 않게 한다 | 가정 |
| 변환 해상도와 최대 크기 | 200 DPI, 긴 변 4000px | 글자 크기를 유지하면서 메모리를 제한한다. 실제 문서로 측정한 값은 아니다 | 가정 |
| 이미지 화소 상한 | 1억 화소 | 용량은 작지만 펼치면 매우 큰 이미지로 메모리가 고갈되는 것을 막는다 | 가정 |
| 오류 메시지의 파일 표시 | 파일 이름 대신 순서 | 파일 이름에 이름이나 주소가 들어 있을 수 있다 | 가정 |
| 글자 위치와 OCR 신뢰도 | 출력에 넣지 않음 | 이를 쓰는 기능의 명세가 아직 없다. 필요해지면 그때 추가한다 | 가정 |
