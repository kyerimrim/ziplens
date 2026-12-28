"""DOC-03 테스트가 함께 쓰는 가상 문서와 요청."""

from functools import cache

from fastapi.testclient import TestClient

from backend.main import app
from backend.tests.analysis.contract_samples import realtor_form_pages
from backend.tests.analysis.helpers import make_pdf
from backend.tests.analysis.registry_samples import EULGU, registry_lines

client = TestClient(app, raise_server_exceptions=False)


def contract_pdf() -> bytes:
    """임대인 홍길동(800101)의 가상 계약서를 만든다."""
    return make_pdf(realtor_form_pages())


def registry_pdf(
    owner: str = "홍길동", front: str = "800101", eulgu: list[str] = EULGU
) -> bytes:
    """소유자가 한 명인 가상 등기부를 만든다."""
    gapgu = [
        f"1 소유권보존 2015년3월2일 제100호 소유자 {owner} {front}-*******",
        "서울특별시 서초구 가상대로 1",
    ]
    return make_pdf([registry_lines(gapgu=gapgu, eulgu=eulgu)])


def encrypted_pdf() -> bytes:
    """암호가 걸린 PDF를 만든다."""
    import pymupdf

    with pymupdf.open() as pdf:
        pdf.new_page()
        return pdf.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw"
        )


def upload(contract: bytes | None = None, registry: bytes | None = None):
    """/extract를 호출한다."""
    files = [
        (name, (f"{name}.pdf", data, "application/pdf"))
        for name, data in (("contract_files", contract), ("registry_files", registry))
        if data is not None
    ]
    return client.post("/extract", files=files)


@cache
def _extracted() -> str:
    import json

    return json.dumps(upload(contract_pdf(), registry_pdf()).json()["data"])


def extracted() -> dict:
    """두 문서를 추출한 응답의 사본을 돌려준다."""
    import json

    return json.loads(_extracted())


def request_of(data: dict, **changes: object) -> dict:
    """/extract 응답을 ReviewRequest로 바꾼다."""
    contract, registry = data["contract"], data["registry"]
    body = {
        "contract": contract["fields"] if contract else None,
        "registry": registry["fields"] if registry else None,
        "identity_matches": data["identity_matches"],
        "contract_extraction_id": data["extraction_id"] if contract else None,
        "registry_extraction_id": data["extraction_id"] if registry else None,
        "masking_states": [data["masking_state"]],
        "extra_phrases": [],
    }
    return {**body, **changes}


def request(**changes: object) -> dict:
    """두 문서의 기본 요청을 만든다."""
    return request_of(extracted(), **changes)


def set_terms(body: dict, *texts: str) -> dict:
    """특약을 바꿔 넣는다."""
    body["contract"]["special_terms"]["value"] = [
        {"number": number, "text": text} for number, text in enumerate(texts, 1)
    ]
    return body


def review(body: dict) -> dict:
    """/review를 호출해 성공 응답의 data를 돌려준다."""
    response = client.post("/review", json=body)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def reviewed(body: dict) -> dict:
    """/review 응답 값을 반영한 다음 요청을 돌려준다."""
    data = review(body)
    state = data["masking_state"]
    return {
        **body,
        **{
            key: data[key]
            for key in ("contract", "registry", "identity_matches", "extra_phrases")
        },
        "masking_states": [state] if state else [],
    }


def approved(body: dict) -> dict:
    """/review를 거쳐 미리보기를 승인한 AnalyzeRequest를 만든다."""
    body = reviewed(body)
    preview = review(body)["preview"]
    return {**body, "approval": preview}
