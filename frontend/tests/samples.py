"""화면 테스트의 가짜 백엔드 응답. 모두 지어낸 값이다."""

import copy
from pathlib import Path

from streamlit.testing.v1 import AppTest

from frontend import api

APP = str(Path(__file__).resolve().parents[1] / "app.py")
HOME = "서울특별시 서초구 가상대로 34"


def field(value: object, confidence: str = "high", source: str | None = None) -> dict:
    """추출 항목 하나를 만든다."""
    return {
        "value": value,
        "source_text": source,
        "confidence": confidence,
        "confirmed": False,
    }


def party(party_id: str, name: str) -> dict:
    """당사자 한 명을 만든다."""
    return {
        "party_id": party_id,
        "name": field(name, source=f"{HOME} 성명 {name}"),
        "address": field(HOME, source=f"주소 {HOME}"),
    }


def contract() -> dict:
    """임대인 2명의 계약서 값을 만든다."""
    return {
        "property_address": field("가상로 12 202호"),
        "landlords": [party("landlord-1", "홍길동"), party("landlord-2", "이영희")],
        "tenants": [party("tenant-1", "김임차")],
        "agents": [],
        "deposit": field(100, "low", "보증금 100원"),
        "monthly_rent": field(None, "low"),
        "start_date": field("2026-01-02"),
        "end_date": field("2028-01-01"),
        "contract_date": field("2025-12-20"),
        "special_terms": field(
            [{"number": n, "text": f"특약 내용 {n}"} for n in (1, 2, 3)]
        ),
        "unreadable_pages": [2],
    }


def registry() -> dict:
    """UNKNOWN 권리와 None인 근저당권 목록을 가진 등기부 값을 만든다."""
    owners = field(
        [{"owner_id": "owner-1", "name": field("홍길동"), "address": field(HOME)}]
    )
    owners["confirmed"] = True
    right = {
        "right_id": "gapgu-1",
        "rank_number": "2",
        "kind": "가압류",
        "status": field("UNKNOWN", "low"),
        "partially_cancelled": False,
    }
    return {
        "property_address": field("가상동 12-3"),
        "road_address": field("가상로 12"),
        "owners": owners,
        "gapgu_restrictions": field([right]),
        "mortgages": field(None, "low"),
        "eulgu_restrictions": field([]),
        "issued_date": field("2026-12-28"),
        "unreadable_pages": [],
    }


def result(fields: dict | None, error: str | None = None) -> dict:
    """DocumentResult를 만든다."""
    page = {"page_number": 1, "text": f"주소 {HOME}", "readable": True}
    return {
        "status": "failed" if error else "success",
        "fields": fields,
        "review_document": None if error else {"pages": [page], "detections": []},
        "error_code": "UNREADABLE_DOCUMENT" if error else None,
        "error_message": error,
    }


class Backend:
    """요청을 기록하고 /review처럼 값을 돌려주는 가짜 백엔드."""

    def __init__(self) -> None:
        self.extracts: list[dict] = []
        self.reviews: list[dict] = []
        self.failures: list[str] = []
        self.extract_error: str | None = None
        self.registry_error: str | None = None
        self.match = "일치"
        self.analyses: list[dict] = []
        self.analyze_errors: list[str | None] = []
        self.response: dict = {"documents": None, "term_signals": []}
        self.pending: list[dict] = []
        self.addresses: list[str] = [HOME]
        self.overflow = False

    def analyze(self, body: dict) -> dict:
        """요청을 기록하고 정해 둔 응답이나 오류를 돌려준다."""
        self.analyses.append(copy.deepcopy(body))
        if self.analyze_errors and (error := self.analyze_errors.pop(0)):
            raise api.ApiError(error)
        return copy.deepcopy(self.response)

    def _state(self, token: str) -> dict:
        """마스킹 후보를 만든다."""
        return {
            "token": token,
            "addresses": list(self.addresses),
            "overflow": self.overflow,
        }

    def extract(self, files: dict) -> dict:
        """올린 문서만 담은 응답을 만든다."""
        self.extracts.append({k: [n for n, _ in v] for k, v in files.items()})
        if self.extract_error:
            raise api.ApiError(self.extract_error)
        number = len(self.extracts)
        documents = {
            "contract": result(contract()),
            "registry": result(None, self.registry_error)
            if self.registry_error
            else result(registry()),
        }
        match = {
            "party_id": "landlord-1",
            "landlord_name": "홍길동",
            "owner_id": "owner-1",
            "owner_name": "홍길동",
            "result": self.match,
            "token": "t",
        }
        return {
            **{k: documents[k] if k in files else None for k in documents},
            "identity_matches": [match],
            "extraction_id": f"id-{number}",
            "masking_state": self._state(f"state-{number}"),
        }

    def review(self, body: dict) -> dict:
        """전화번호를 가리고 특약이 있으면 미리보기를 만든다."""
        self.reviews.append(copy.deepcopy(body))
        if self.failures:
            raise api.ApiError(self.failures.pop(0))
        data = copy.deepcopy(body)
        terms = []
        if data["contract"]:
            for term in data["contract"]["special_terms"]["value"] or []:
                term["text"] = term["text"].replace("010-1234-5678", "[전화번호]")
                terms.append(dict(term))
        people = []
        if data["contract"]:
            for group in ("landlords", "tenants", "agents"):
                people += data["contract"][group]
        for person in people:
            address = person["address"]["value"]
            if address and address not in self.addresses:
                self.addresses.append(address)
        matches = data["identity_matches"]
        if data["contract_extraction_id"] != data["registry_extraction_id"]:
            landlords = data["contract"]["landlords"] if data["contract"] else []
            matches = [
                {
                    "party_id": p["party_id"],
                    "landlord_name": p["name"]["value"],
                    "owner_id": None,
                    "owner_name": None,
                    "result": "확인 불가",
                    "token": None,
                }
                for p in landlords
            ]
        return {
            "contract": data["contract"],
            "registry": data["registry"],
            "identity_matches": matches,
            "masking_state": self._state("merged"),
            "extra_phrases": data["extra_phrases"],
            "excluded_phrase_count": 0,
            "cleared_fields": [],
            "pending_fields": list(self.pending),
            "preview": {"terms": terms, "token": "p"} if terms else None,
            "preview_error": None,
        }


FILE = ("a.pdf", b"%PDF-1.4", "application/pdf")


def upload(app: AppTest, *kinds: str) -> None:
    """지정한 문서의 업로드 칸에 파일을 넣고 추출한다."""
    for index, kind in enumerate(("contract", "registry")):
        if kind in kinds:
            app.file_uploader[index].upload(*FILE)
    app.button(key="extract").click().run()


def widget(app: AppTest, kind: str, name: str) -> object:
    """회차와 관계없이 이름으로 입력 칸을 찾는다."""
    for item in getattr(app, kind):
        if item.key and item.key.partition(":")[2] == name:
            return item
    raise AssertionError(f"{kind} {name} 없음")


def screen_text(app: AppTest) -> str:
    """화면에 보이는 글과 입력 값을 모은다."""
    kinds = ("text", "markdown", "caption", "warning", "info", "error", "success")
    texts = [str(e.value) for kind in kinds for e in getattr(app, kind)]
    texts += [str(e.value) for e in [*app.text_input, *app.text_area]]
    return "\n".join(texts)


def session_dump(app: AppTest) -> str:
    """세션의 모든 키와 값을 문자열로 만든다."""
    return str(app.session_state._state.filtered_state)


def open_app(*kinds: str) -> AppTest:
    """화면을 열고 필요하면 문서를 올린다."""
    app = AppTest.from_file(APP, default_timeout=30).run()
    if kinds:
        upload(app, *kinds)
    return app
