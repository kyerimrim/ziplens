"""POST /analyze (RPT-01). LLM과 법령 조회는 가짜다."""

import logging
import tempfile
from datetime import UTC, datetime

import pytest

from backend.analysis.check.checker import check_documents
from backend.analysis.terms import checker as terms_checker
from backend.core.body import MAX_JSON_BYTES
from backend.document.review import service as review_service
from backend.document.review.schemas import AnalyzeRequest
from backend.report import service
from backend.tests.analysis.terms_samples import RENEWAL, FakeClient, FakeLaws
from backend.tests.document.review_samples import approved, client, request, set_terms

FAILED = "분석하지 못했습니다. 잠시 후 다시 시도해 주세요."
MARK = "표식QZX"


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    """LLM과 법령 조회를 가짜로 바꾼다."""
    fake = FakeClient()
    FakeLaws(monkeypatch)
    monkeypatch.setattr(terms_checker, "get_client", lambda: fake)
    return fake


def _spy(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """두 점검의 호출을 기록한다."""
    calls: list[str] = []
    for name in ("check_documents", "check_terms"):
        monkeypatch.setattr(service, name, lambda *a, n=name: calls.append(n))
    return calls


def _fail(*args: object) -> None:
    """입력의 표식을 담은 예외를 낸다."""
    raise ValueError(MARK)


def _post(body: dict):
    return client.post("/analyze", json=body)


def _confirmed_names(body: dict) -> dict:
    """이름을 확인한 것으로 표시한다."""
    for party in body["contract"]["landlords"]:
        party["name"]["confirmed"] = True
    owners = body["registry"]["owners"]
    owners["confirmed"] = True
    for owner in owners["value"]:
        owner["name"]["confirmed"] = True
    return body


@pytest.mark.parametrize("drop", [None, "contract", "registry"])
def test_rpt01_ac1_response_matches_direct_checks(llm, drop: str | None) -> None:
    """응답은 분석 준비와 두 점검을 직접 실행한 결과와 같다."""
    # given
    body = set_terms(request(), RENEWAL)
    if drop:
        body[drop] = None
        body[f"{drop}_extraction_id"] = None
    body = approved(body) if drop != "contract" else {**body, "approval": None}

    # when
    response = _post(body)

    # then
    assert response.status_code == 200, response.text
    data = review_service.prepare_analysis(AnalyzeRequest.model_validate(body))
    documents = check_documents(data, datetime.now(UTC))
    signals = terms_checker.check_terms(data).signals
    assert response.json()["data"] == {
        "documents": documents.model_dump(mode="json"),
        "term_signals": [s.model_dump(mode="json") for s in signals],
    }
    assert "initial_statuses" not in response.text
    assert "llm_traces" not in response.text


@pytest.mark.parametrize("approval", ["omit", None])
def test_rpt01_ac2_unreviewed_request_is_reprocessed(llm, approval) -> None:
    """검토를 거치지 않은 요청은 다시 마스킹하고 신원 비교를 믿지 않는다."""
    # given
    body = _confirmed_names(set_terms(request(), "연락처 010-1234-5678로 통지한다."))
    for match in body["identity_matches"]:
        match.update(result="일치", token="forged")
    if approval is None:
        body["approval"] = None

    # when
    response = _post(body)

    # then
    assert response.status_code == 200, response.text
    assert "010-1234-5678" not in response.text
    data = response.json()["data"]
    codes = {s["rule_id"]: s["reason_code"] for s in data["documents"]["signals"]}
    assert codes["IDENTITY"] == "IDENTITY_UNAVAILABLE"
    llm_codes = [
        s["reason_code"] for s in data["term_signals"] if s["rule_id"] == "TERM_LLM"
    ]
    assert llm_codes == ["EXTERNAL_BLOCKED"]
    assert llm.contents == []


@pytest.mark.parametrize("broken", ["check_documents", "check_terms"])
def test_rpt01_ac3_one_failed_check_is_none(llm, monkeypatch, broken: str) -> None:
    """한쪽 점검만 실패하면 그쪽만 None이다."""
    # given
    body = approved(set_terms(request(), RENEWAL))
    monkeypatch.setattr(service, broken, _fail)

    # when
    response = _post(body)

    # then
    assert response.status_code == 200
    data = response.json()["data"]
    failed, other = ("documents", "term_signals")
    if broken == "check_terms":
        failed, other = other, failed
    assert data[failed] is None
    assert data[other]


@pytest.mark.parametrize(
    "broken", [("check_documents", "check_terms"), ("prepare_analysis",)]
)
def test_rpt01_ac3_total_failure_is_500(llm, monkeypatch, broken) -> None:
    """두 점검이 모두 실패하거나 준비가 실패하면 500이다."""
    # given
    body = approved(set_terms(request(), RENEWAL))
    for name in broken:
        monkeypatch.setattr(service, name, _fail)

    # when
    response = _post(body)

    # then
    assert response.status_code == 500
    assert response.json()["message"] == FAILED


def test_rpt01_ac4_invalid_requests_skip_checks(monkeypatch) -> None:
    """크기, 타입, ID, 문서 없음을 점검 전에 거부한다."""
    # given
    calls = _spy(monkeypatch)
    typed = request()
    typed["contract"]["deposit"]["value"] = "협의"
    duplicated = request()
    duplicated["contract"]["landlords"] *= 2
    empty = request(
        contract=None,
        registry=None,
        contract_extraction_id=None,
        registry_extraction_id=None,
    )
    headers = {"content-type": "application/json"}

    # when
    too_big = client.post(
        "/analyze", content=b" " * (MAX_JSON_BYTES + 1), headers=headers
    )
    limit = client.post("/analyze", content=b" " * MAX_JSON_BYTES, headers=headers)
    statuses = [_post(body).status_code for body in (typed, duplicated, empty)]

    # then
    assert [too_big.status_code, *statuses] == [413, 422, 400, 400]
    assert limit.status_code != 413
    assert calls == []


@pytest.mark.parametrize(
    ("broken", "status"),
    [((), 200), (("check_terms",), 200), (("check_documents", "check_terms"), 500)],
)
def test_rpt01_ac5_nothing_leaks_or_is_saved(
    llm, monkeypatch, tmp_path, caplog, capfd, broken, status
) -> None:
    """입력과 예외 메시지가 로그, 콘솔, 오류 응답, 파일에 남지 않는다."""
    # given
    body = set_terms(request(), f"{MARK} 특약")
    body["contract"]["landlords"][0]["name"]["value"] = MARK
    body["contract"]["landlords"][0]["address"]["value"] = f"{MARK} 주소"
    for name in broken:
        monkeypatch.setattr(service, name, _fail)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    caplog.set_level(logging.DEBUG)

    # when
    response = _post(body)

    # then
    assert response.status_code == status
    assert MARK not in caplog.text + "".join(capfd.readouterr())
    if status != 200:
        assert MARK not in response.text
    names = {"check_documents": "문서 대조", "check_terms": "특약 점검"}
    for name in broken:
        assert f"{names[name]} 실패: ValueError" in caplog.text
    assert list(tmp_path.iterdir()) == []
