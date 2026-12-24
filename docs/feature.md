# ZipLens 기능명세서

> 기준 문서: [ziplens.md](./ziplens.md) | 작성일: 2026-12-22 | 개발 방식: SDD(명세 주도 개발)
>
> 이 문서는 개발의 기준이다. 코드와 명세가 다르면 명세를 먼저 고친 뒤 코드를 고친다.

## 0. 구현 규칙 (auto mode 포함)

1. **`[필수]` 기능 11개를 아래 순서대로 구현한다.**
   DOC-01 → DOC-02 → ANL-01 → ANL-02 → DOC-03 → LAW-01 → LAW-02 → ANL-03 → ANL-04 → LAW-03 → RPT-01
2. **`[선택]` 기능은 사용자가 ID를 지정해 요청할 때만 구현한다.** auto mode에서 임의로 시작하지 않는다.
3. **기능을 개발하기 전에 상세 명세 `docs/specs/{ID}.md`를 먼저 쓰고, 사용자 확인을 받은 뒤 구현한다.** 상세 명세 항목: 목적 · 입력 · 출력(Pydantic 모델) · 처리 규칙 · 예외/실패 처리 · 수용 기준(Given-When-Then, AC 번호)
4. `[필수]` 코드는 `[선택]` 기능에 의존하지 않는다.
5. [MVP 외 추후 구현](#3-mvp-외-추후-구현) 항목은 구현하지 않는다.
6. 수용 기준(AC)을 pytest로 작성하고 모두 통과하면 그 기능은 완료다. 완료하면 기능 목록의 체크박스를 `[x]`로 바꾼다. 테스트 이름에는 AC ID를 넣는다. 예: `test_doc01_ac1_text_pdf_skips_ocr`
7. 명세에 없는 동작이 필요하면 구현을 멈추고 사용자에게 묻는다.

### 공통 원칙

- **상태값** `SignalStatus`: `확인 필요` / `신호 없음` / `점검 보류`. "안전"이라는 상태와 문구는 어디에도 쓰지 않는다.
- **★필드**: 중요 필드. 값이 없거나 사용자가 확인(`confirmed=true`)하지 않았으면, 그 필드를 쓰는 규칙은 `점검 보류`다.
- **저장하지 않음**: 원본 문서, 추출 텍스트, 분석 결과는 서버에 저장하지 않는다. 사용자 상태는 Streamlit 세션만 가진다.
- **외부 전송 제한**: 외부 LLM에는 마스킹한 특약 텍스트, 검색된 조문, (챗봇일 때) 마스킹한 분석 결과만 보낸다. 이름과 주소 원문은 보내지 않는다.
- **LLM 어댑터**: `LLMClient` 인터페이스 하나에 Groq(개발용)와 Claude Haiku 5.5(배포 기본) 구현을 둔다.
- **면책 문구**: 모든 결과와 챗봇 답변에 "본 결과는 사전 점검 보조 정보이며 법률 자문이 아닙니다. 계약 전 전문가 확인을 권장합니다."를 붙인다.
- **하드 목표**: 가짜 인용 0건, 문서 대조 규칙이 가상 문서 라벨과 100% 일치.

---

## 1. 기능 목록

| 구현 여부 | ID | 우선순위 | 기능 | 의존 | 상세 명세 |
|---|---|---|---|---|---|
| [ ] | DOC-01 | [필수] | 업로드·텍스트 추출 | - | [DOC-01.md](./specs/DOC-01.md) |
| [ ] | DOC-02 | [필수] | 개인정보 탐지·마스킹 | DOC-01 | [DOC-02.md](./specs/DOC-02.md) |
| [ ] | ANL-01 | [필수] | 계약서 구조화 | DOC-01 | [ANL-01.md](./specs/ANL-01.md) |
| [ ] | ANL-02 | [필수] | 등기부 구조화 | DOC-01 | [ANL-02.md](./specs/ANL-02.md) |
| [ ] | DOC-03 | [필수] | 사용자 검토·수정 | DOC-02, ANL-01, ANL-02 | [DOC-03.md](./specs/DOC-03.md) |
| [ ] | LAW-01 | [필수] | 법령 조문 검색 | - | [LAW-01.md](./specs/LAW-01.md) |
| [ ] | LAW-02 | [필수] | 인용 검증 | LAW-01 | [LAW-02.md](./specs/LAW-02.md) |
| [ ] | ANL-03 | [필수] | 문서 대조 규칙 | DOC-03 | [ANL-03.md](./specs/ANL-03.md) |
| [ ] | ANL-04 | [필수] | 특약 위험 신호 점검 | DOC-03, LAW-01, LAW-02 | [ANL-04.md](./specs/ANL-04.md) |
| [ ] | LAW-03 | [필수] | 법령 Q&A 챗봇 | LAW-01, LAW-02 | [LAW-03.md](./specs/LAW-03.md) |
| [ ] | RPT-01 | [필수] | 기본 결과 화면 | ANL-03, ANL-04 | [RPT-01.md](./specs/RPT-01.md) |
| [ ] | RPT-02 | [선택] | 신호 분류·계약 전 점검목록 | RPT-01 | [RPT-02.md](./specs/RPT-02.md) |
| [ ] | RPT-03 | [선택] | 실거래가 비교 | ANL-01 | [RPT-03.md](./specs/RPT-03.md) |
| [ ] | DOC-04 | [선택] | 추가 파일 확인 | DOC-01~03, ANL-02, ANL-03, RPT-02 | [DOC-04.md](./specs/DOC-04.md) |
| [ ] | LAW-04 | [선택] | 챗 로그 저장(동의 시) | LAW-03 | [LAW-04.md](./specs/LAW-04.md) |

처리 흐름: 업로드·추출(DOC-01) → 마스킹(DOC-02) → 구조화(ANL-01/02) → 사용자 검토(DOC-03) → 대조(ANL-03) + 특약 점검(ANL-04, LAW-01/02 사용) → 결과(RPT-01) → 세션 데이터 삭제

---

## 2. 공통 데이터 모델 (Pydantic)

| 모델 | 정의 위치 | 비고 |
|---|---|---|
| `SignalStatus` | 공통 | Enum: `확인 필요`, `신호 없음`, `점검 보류` |
| `Field[T]` | ANL-01 | `value`, `source_text`, `confidence`, `confirmed` |
| `PageText`, `ExtractedDocument` | DOC-01 | |
| `PiiDetection`, `MaskedDocument` | DOC-02 | 원문 PII 값은 담지 않음 |
| `ContractFields`, `SpecialTerm` | ANL-01 | |
| `RegistryFields`, `Owner`, `Restriction`, `Mortgage` | ANL-02 | |
| `ExtractResponse` | DOC-03 | `/extract` 응답 |
| `AnalyzeRequest`, `AnalyzeResponse` | DOC-03, RPT-01 | |
| `Signal` | ANL-03 | 모든 판정 결과의 공통 형식 |
| `LlmTermJudgement` | ANL-04 | LLM JSON 출력 스키마 |
| `LawSearchRequest`, `LawArticle` | LAW-01 | |
| `CitationCheck` | LAW-02 | |
| `ChatRequest`, `ChatTurn`, `AnalysisContext`, `ChatResponse` | LAW-03 | |
| `Report`, `ReportCategory`, `ChecklistItem` | RPT-02 [선택] | |
| `MarketCompareRequest`, `MarketCompareResponse` | RPT-03 [선택] | |
| `ChatFeedbackRequest` | LAW-04 [선택] | |

---

## 3. MVP 외 추후 구현

이번 MVP에서는 구현하지 않고, 이후 확장할 때 검토한다.

- 전세 위험 예측 모델(실제 라벨 데이터를 확보하기 전에는 확률 예측을 제공하지 않음)
- 로그인 및 분석 결과 선택 저장
- 부동산 뉴스·시장 동향(NAVER News API)
- 청년 주거 지원 정책·공공임대 공고 안내
- 등기사항증명서 발급·자동 조회 연동
- 단독/다가구·아파트 실거래가 비교
- LLM fine-tuning(챗 로그로 하는 학습 포함)

---

## 4. 바뀐 내용

이 문서와 다르게 정한 결정을 기록한다. 위 본문과 충돌하면 이 항목이 우선한다.

| 날짜 | 대상 | 내용 |
|---|---|---|
| 2026-12-22 | 0장 규칙 3 | 상세 명세 항목에 '범위 제외'와 '결정 기록'을 추가한다. 양식은 `spec-specify` 스킬의 템플릿을 따른다. |
| 2026-12-22 | 0장 규칙 3 | 명세 확인과 구현 사이에 계획 단계를 추가한다. `docs/plan/{ID}.md`를 작성하고 사용자 확인을 받은 뒤 구현한다. |
| 2026-12-24 | DOC-02 | 주민등록번호는 뒷자리만이 아니라 앞·뒷자리를 모두 가린다(ziplens.md 2장과 다름). |
| 2026-12-24 | 2장 공통 모델 | `MaskedPage`를 DOC-02에 추가한다. `PiiDetection`은 원문 값을 담지 않지만, 검토용 `MaskedDocument`의 텍스트에는 대조에 필요한 이름, 주소, 종류를 알 수 없는 번호가 남는다. |
| 2026-12-24 | DOC-03 | 거주지 주소는 화면에서 기본으로 가리고 '원문보기'로 보여 준다. 누락된 이름과 주소를 사용자가 직접 입력할 수 있게 한다. |
| 2026-12-24 | ANL-04 | 마스킹에 실패하면 외부 LLM을 호출하지 않는다. LLM 판정은 `점검 보류`로 두고 사유와 재시도 방법을 안내하며, 규칙 기반 점검은 계속한다. |
| 2026-12-24 | ANL-01, ANL-02, ANL-03, DOC-03 | 동명이인을 걸러내기 위해 계약서 임대인과 등기부 소유자의 주민등록번호 앞 6자리를 서버 안에서 비교한다. 번호는 API 응답, 화면, 외부 LLM, 로그에 내보내지 않고 `일치`/`불일치`/`확인 불가` 결과만 전달한다. 일치해도 본인으로 확정하지 않고 참고 신호로만 쓴다. 비교 시점은 DOC-03의 `/extract` 설계에서 정한다. |
