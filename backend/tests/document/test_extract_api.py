import tempfile

import pytest

from backend.core.exceptions import BadRequestException
from backend.document.review import extraction
from backend.document.service import extract_document
from backend.tests.analysis.helpers import make_document
from backend.tests.analysis.registry_samples import registry_lines
from backend.tests.document.review_samples import (
    client,
    contract_pdf,
    encrypted_pdf,
    registry_pdf,
    request_of,
    upload,
)

LIMIT = 100 * 1024 * 1024
NUMBERS = ("800101", "900202", "2******", "010-1234-5678", "010-9876-5432")


def test_doc03_ac1_two_documents_succeed_without_personal_data() -> None:
    """두 문서가 성공하고 확인 표시는 모두 거짓이며 번호가 없다."""
    # when
    response = upload(contract_pdf(), registry_pdf())

    # then
    data = response.json()["data"]
    assert data["contract"]["status"] == data["registry"]["status"] == "success"
    assert data["contract"]["fields"]["deposit"]["value"] == 100_000_000
    assert '"confirmed":true' not in response.text
    assert not any(number in response.text for number in NUMBERS)


def test_doc03_ac2_single_document() -> None:
    """올리지 않은 문서는 None이고 신원 비교는 확인 불가나 빈 목록이다."""
    # when
    contract = upload(contract=contract_pdf()).json()["data"]
    registry = upload(registry=registry_pdf()).json()["data"]

    # then
    assert contract["registry"] is None and registry["contract"] is None
    assert [m["result"] for m in contract["identity_matches"]] == ["확인 불가"]
    assert registry["identity_matches"] == []


def test_doc03_ac3_one_failure_keeps_other() -> None:
    """한 문서만 실패하면 200이고 다른 문서는 성공이다."""
    # when
    first = upload(contract_pdf(), encrypted_pdf())
    second = upload(encrypted_pdf(), registry_pdf())

    # then
    for response, ok, bad in (
        (first, "contract", "registry"),
        (second, "registry", "contract"),
    ):
        data = response.json()["data"]
        assert response.status_code == 200
        assert data[ok]["status"] == "success"
        assert data[bad]["error_code"] == "UNREADABLE_DOCUMENT"
        assert "암호" in data[bad]["error_message"]


def test_doc03_ac4_no_file_or_all_failed() -> None:
    """파일이 없으면 400, 모두 실패하면 먼저 실패한 문서의 상태 코드다."""
    # when
    empty = client.post("/extract")
    both = upload(b"not a document", encrypted_pdf())
    one = upload(registry=encrypted_pdf())

    # then
    assert empty.status_code == 400
    assert both.status_code == 415 and both.json()["code"] == "UNSUPPORTED_FILE"
    assert "계약서:" in both.json()["message"]
    assert "등기부:" in both.json()["message"]
    assert one.status_code == 422


def test_doc03_ac5_large_file_stays_in_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    """1MB를 넘는 파일도 임시 파일로 옮기지 않는다."""
    # given
    sizes = []

    def spy(contract: list[bytes], registry: list[bytes]) -> None:
        sizes.append(len(contract[0]))
        raise BadRequestException("spy")

    def fail(self: object) -> None:
        raise AssertionError("임시 파일")

    monkeypatch.setattr(extraction, "extract", spy)
    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", fail)

    # when
    response = upload(contract=b"0" * (3 * 1024 * 1024))

    # then
    assert response.json()["message"] == "spy"
    assert sizes == [3 * 1024 * 1024]


@pytest.mark.parametrize("chunked", [False, True])
def test_doc03_ac5_over_100mb_is_rejected(
    monkeypatch: pytest.MonkeyPatch, chunked: bool
) -> None:
    """100MB보다 1바이트 크면 길이 헤더가 없어도 413이다."""
    # given
    called = []
    monkeypatch.setattr(extraction, "extract", lambda *args: called.append(args))
    head = (
        b'--b\r\nContent-Disposition: form-data; name="contract_files"; '
        b'filename="a.pdf"\r\n\r\n'
    )
    body = head + b"0" * (LIMIT + 1 - len(head))

    # when
    response = client.post(
        "/extract",
        content=iter([body]) if chunked else body,
        headers={"content-type": "multipart/form-data; boundary=b"},
    )

    # then
    assert response.status_code == 413
    assert "100MB" in response.json()["message"]
    assert called == []


def test_doc03_ac31_structure_receives_raw_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """구조화에는 마스킹 전 문서를 넘기고 응답에는 번호가 없다."""
    # given
    received = []
    original = extraction.structure_contract

    def spy(document: object) -> object:
        received.append(document.pages[0].text)
        return original(document)

    monkeypatch.setattr(extraction, "structure_contract", spy)

    # when
    response = upload(contract_pdf(), registry_pdf())

    # then
    assert "800101-2******" in received[0]
    assert response.json()["data"]["identity_matches"][0]["result"] == "일치"
    assert "800101" not in response.text


@pytest.mark.parametrize(("count", "status"), [(500, "success"), (501, "failed")])
def test_doc03_ac48_too_many_rights_fails_document(
    monkeypatch: pytest.MonkeyPatch, count: int, status: str
) -> None:
    """권리가 501건이면 등기부만 실패하고 500건은 검토까지 통과한다."""
    # given
    eulgu = [
        line
        for number in range(1, count + 1)
        for line in (
            f"{number} 전세권설정 2022년2월2일 제{number}호 설정계약 전세금 금1원",
            "전세권자 최지우",
        )
    ]
    huge = make_document("\n".join(registry_lines(eulgu=eulgu)))
    monkeypatch.setattr(
        extraction,
        "extract_document",
        lambda files: huge if files == [b"huge"] else extract_document(files),
    )

    # when
    data = upload(contract_pdf(), b"huge").json()["data"]

    # then
    assert data["registry"]["status"] == status
    assert data["contract"]["status"] == "success"
    if status == "failed":
        assert "너무 많아" in data["registry"]["error_message"]
    else:
        assert client.post("/review", json=request_of(data)).status_code == 200
