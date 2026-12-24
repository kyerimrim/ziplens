# DOC-01 업로드·텍스트 추출 구현 계획

> 상태: 승인 | 명세: [DOC-01.md](../specs/DOC-01.md) | 수정일: 2026-12-24

## 1. 접근 방법
서비스 함수 `extract_document(files)` 하나가 전체 흐름을 맡는다. 먼저 모든 파일을 검사하고, 통과하면 파일 순서대로 페이지를 처리한다. PDF 페이지는 PyMuPDF로 텍스트를 직접 꺼내고, 글자가 부족한 페이지와 이미지만 PaddleOCR로 읽는다. OCR은 `Callable[[Image.Image], str]` 인자로 받아서 테스트에서 가짜 함수로 바꾼다. 예외는 기존 `AppException` 구조를 쓰고, `backend/core/exception_handler.py`는 고치지 않는다.

## 2. 파일 구조
| 경로 | 구분 | 역할 |
|---|---|---|
| `pyproject.toml`, `uv.lock` | 수정 | 새 패키지 |
| `backend/core/exceptions.py` | 수정 | 새 예외 3개 |
| `backend/document/__init__.py` | 생성 | 패키지 표시 |
| `backend/document/schemas.py` | 생성 | `PageText`, `ExtractedDocument` |
| `backend/document/service.py` | 생성 | `extract_document`: 검사, 텍스트 추출, 이미지 보정, 실패 처리 |
| `backend/document/ocr.py` | 생성 | `recognize_text`: PaddleOCR 호출 |
| `backend/tests/core/test_exception_handler.py` | 수정 | 기존 parametrize에 새 예외 3개 추가 |
| `backend/tests/document/test_document_service.py` | 생성 | AC1~AC17 |
| `backend/tests/document/test_ocr.py` | 생성 | AC18 (`integration`) |

## 3. 기술 결정
| 항목 | 결정 | 이유 | 구분 |
|---|---|---|---|
| OCR 실행 엔진 | PaddleOCR + ONNX Runtime, CPU | 추론 전용이라 작다. CPU 추론 오류(Paddle #77340)가 보고된 paddlepaddle 3.3.x를 쓰지 않는다 | 사용자 답변 |
| PDF 처리 | PyMuPDF로 텍스트형 페이지를 직접 추출 | 불필요한 OCR을 줄인다 | 사용자 답변 |
| PyMuPDF 버전 | 1.28.2 이상 2 미만 | 2.x는 쓰지 않는 레이아웃 분석 패키지까지 설치한다 | 가정 |
| OCR 모델 | `PP-OCRv5_mobile_det` + `korean_PP-OCRv5_mobile_rec` | 합쳐서 약 17MB라 CPU와 작은 서버에 맞다. `lang="korean"`의 기본 검출 모델은 88MB인 server용이다. AC18이 실패하면 server용으로 바꾼다 | 가정 |
| PaddleOCR 부가 기능 | 방향 분류, 펴기, 글줄 방향 보정을 모두 끔 | 명세 R6의 보정 범위를 넘지 않는다 | 가정 |
| OCR 모델 생성 | 첫 호출 때 한 번 만들고 재사용. `paddleocr` import도 이때 한다 | 기본 테스트와 서버 시작이 느려지지 않는다. 생성 실패는 OCR 엔진 오류(E8, E10)로 처리된다 | 가정 |
| 동시 호출 | `extract_document`를 `Lock` 하나로 감싸 한 번에 하나씩 처리 | PyMuPDF는 멀티스레드를 지원하지 않고, FastAPI의 `def` API는 여러 스레드에서 실행된다 | 가정 |
| 이미지 검사 | 파일마다 끝까지 디코딩한 뒤 버리고, 추출할 때 다시 연다 | 큰 이미지 20장을 동시에 메모리에 두지 않는다 | 가정 |
| 검사 순서 | 파일마다 0바이트 → 크기 → 형식 → 화소·손상·암호, 마지막에 합계 페이지 수. 먼저 걸린 오류 하나만 알린다 | 비용이 적은 검사부터 한다 | 가정 |
| MuPDF 메시지 | 콘솔 출력을 끔 | 손상된 PDF의 내용 일부가 로그에 섞일 수 있다(R9) | 가정 |
| 테스트 문서 | 테스트 안에서 PyMuPDF와 Pillow로 생성 | 가상 문서만 쓰고, 내장 한글 글꼴이 있어 글꼴 파일이 필요 없다 | 가정 |

**새 패키지** (모두 실행용)
- `pymupdf>=1.28.2,<2`: PDF 텍스트 추출과 이미지 변환. 라이선스가 AGPL-3.0 또는 상용이므로, 서비스를 공개 배포할 때 소스 공개 의무를 확인해야 한다.
- `pillow`: 이미지 열기, EXIF 회전, 크기 조정
- `paddleocr>=3.8,<3.9`: 한국어 OCR. OpenCV, pandas 등이 함께 설치된다.
- `onnxruntime`: OCR 모델 실행 엔진
- `numpy`: PaddleOCR에 넘길 이미지 배열 변환

OCR 모델은 처음 실행할 때 인터넷에서 사용자 홈의 `.paddlex` 폴더로 내려받는다. 문서 내용은 전송하지 않는다.

## 4. 작업 목록
- [ ] **T1** (준비) 새 패키지 설치
  - 테스트: 없음. 기존 테스트가 통과하는지 확인
  - 구현: `uv add`로 3장의 패키지 5개 추가
- [ ] **T2** 텍스트 PDF를 OCR 없이 추출 (AC1)
  - 테스트: `backend/tests/document/test_document_service.py` `test_doc01_ac1_text_pdf_skips_ocr`
  - 구현: `schemas.py`에 명세 4장의 모델, `service.py`에 텍스트 추출과 `page_number` 부여 (R1, R4). `ocr`은 T10 전까지 필수 인자
- [ ] **T3** 글자가 부족한 페이지와 이미지를 OCR하고 순서대로 합치기 (AC2, AC3)
  - 테스트: `test_doc01_ac2_only_page_under_30_chars_uses_ocr`, `test_doc01_ac3_mixed_files_keep_page_order`
  - 구현: `service.py`에 내용 기반 형식 판별, 200 DPI 변환, OCR 호출 (R1, R2, R5)
- [ ] **T4** OCR 전 이미지 보정 (AC5, AC6, AC7)
  - 테스트: `test_doc01_ac5_exif_rotation_is_applied`, `test_doc01_ac6_large_image_is_resized`, `test_doc01_ac7_large_pdf_page_is_limited`
  - 구현: `service.py`에 EXIF 회전과 긴 변 4000px 제한. PDF는 변환 배율부터 제한해 큰 이미지를 만들지 않는다 (R6)
- [ ] **T5** 파일 없음과 지원하지 않는 형식 거부 (AC4, AC11)
  - 테스트: `test_doc01_ac4_unsupported_file_is_rejected`, `test_doc01_ac11_empty_list_is_rejected`, `test_exception_handler.py`의 parametrize에 새 예외 3개
  - 구현: `core/exceptions.py`에 새 예외 3개, `service.py`에 검사 단계 (R2, R3, E1, E2)
- [ ] **T6** 손상·암호·한도 초과 거부 (AC12, AC13, AC14)
  - 테스트: `test_doc01_ac12_broken_file_is_rejected_before_ocr`, `test_doc01_ac13_encrypted_pdf_is_rejected`, `test_doc01_ac14_size_and_page_limits`
  - 구현: `service.py` 검사 단계에 추가 (R3, E3, E4, E5, E6)
- [ ] **T7** 일부 페이지를 못 읽어도 계속 진행 (AC8, AC9, AC10)
  - 테스트: `test_doc01_ac8_short_text_layer_is_fallback`, `test_doc01_ac9_blank_page_is_marked_unreadable`, `test_doc01_ac10_ocr_error_page_is_marked_unreadable`
  - 구현: `service.py`에 텍스트 레이어 대체, `readable=false` 표시, OCR 예외 처리 (R7, R8, E7, E8)
- [ ] **T8** 모든 페이지를 못 읽으면 에러 (AC15, AC16)
  - 테스트: `test_doc01_ac15_all_blank_pages_raise_unreadable`, `test_doc01_ac16_all_ocr_errors_raise_unavailable`
  - 구현: `service.py`에서 OCR 오류 발생 여부로 예외 구분 (E9, E10)
- [ ] **T9** 문서 내용을 저장하거나 로그에 남기지 않기 (AC17)
  - 테스트: `test_doc01_ac17_content_is_not_logged_or_saved`. 로그, 콘솔 출력, 예외 메시지, 작업 폴더, 임시 폴더를 확인
  - 구현: `service.py`에서 로그에 페이지 번호만 남기고 MuPDF 메시지 출력을 끔 (R9)
- [ ] **T10** 실제 OCR 연결 (AC18)
  - 테스트: `backend/tests/document/test_ocr.py` `test_doc01_ac18_real_ocr_reads_korean` (`integration`)
  - 구현: `ocr.py`의 `recognize_text`가 RGB 이미지를 BGR 배열로 바꿔 PaddleOCR에 넘기고 `rec_texts`를 줄바꿈으로 합친다. `extract_document`의 `ocr` 기본값으로 지정하고 `Lock`을 적용 (R5)

## 5. 검증 명령어
- 작업별: `uv run pytest backend/tests/document -k "ac1_"`처럼 해당 AC 번호로 실행
- AC18: `uv run pytest -m integration backend/tests/document` (사용자 요청이 있을 때 실행. 첫 실행에 모델을 내려받음)
- 전체 완료 조건: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
