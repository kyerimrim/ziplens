import gc
import logging
import tempfile

import pytest

from backend.analysis.schemas import LandlordIdentifier, OwnerIdentifier
from backend.core.session import engine
from backend.document.review import extraction, identity, tokens
from backend.tests.document.review_samples import (
    approved,
    client,
    contract_pdf,
    registry_pdf,
    request,
    review,
    set_terms,
    upload,
)
from backend.tests.document.test_review_preview import prepare

SECRETS = ("800101", "900202", "010-1234-5678", "010_1234_5678", "홍길동", "비밀특약")


def test_doc03_ac32_tokens_reject_tampering() -> None:
    """용도, 내용, 만료 시각을 바꾼 토큰은 거부한다."""
    # given
    token = tokens.sign("identity", {"a": 1}, 60)
    expires, mac = token.split(".")

    # when / then
    assert tokens.verify("identity", {"a": 1}, token)
    assert not tokens.verify("approval", {"a": 1}, token)
    assert not tokens.verify("identity", {"a": 2}, token)
    assert not tokens.verify("identity", {"a": 1}, f"{int(expires) + 1}.{mac}")
    for bad in (None, "", "가.나", f"{expires}.가"):
        assert not tokens.verify("identity", {"a": 1}, bad)


def _match(body: dict) -> dict:
    return body["identity_matches"][0]


@pytest.mark.parametrize(
    "change",
    [
        lambda b: _match(b).update(result="불일치"),
        lambda b: _match(b).update(token=None),
        lambda b: _match(b).update(token="9999999999." + "0" * 64),
        lambda b: _match(b).update(token=tokens.sign("approval", {"a": 1}, 60)),
        lambda b: (
            _match(b).update(party_id="landlord-2"),
            b["contract"]["landlords"][0].update(party_id="landlord-2"),
        ),
    ],
)
def test_doc03_ac32_forged_match_becomes_unknown(change: object) -> None:
    """꾸며 낸 비교 결과는 확인 불가다."""
    # given
    body = request()
    change(body)

    # when
    data = review(body)
    result = prepare(body)

    # then
    assert [m["result"] for m in data["identity_matches"]] == ["확인 불가"]
    assert [m.result for m in result.identity_matches] == ["확인 불가"]


def test_doc03_ac32_expired_match(monkeypatch: pytest.MonkeyPatch) -> None:
    """바꾸지 않은 결과는 일치이고 24시간이 지나면 확인 불가다."""
    # given
    body = request()
    before = review(body)["identity_matches"][0]["result"]
    later = tokens.now() + tokens.DAY
    monkeypatch.setattr(tokens, "now", lambda: later)

    # when
    data = review(body)

    # then
    assert before == "일치"
    assert data["identity_matches"][0]["result"] == "확인 불가"


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b["contract"]["deposit"].update(value=1),
        lambda b: b["contract"]["tenants"][0]["name"].update(value="새임차"),
        lambda b: b["registry"]["mortgages"]["value"][0]["status"].update(
            value="CANCELLED"
        ),
        lambda b: b.update(extra_phrases=["없는 문구"]),
        lambda b: b.update(registry_extraction_id="new"),
    ],
)
def test_doc03_ac39_any_value_change_invalidates(change: object) -> None:
    """마스킹 결과가 같아도 값이 바뀌면 승인을 쓸 수 없다."""
    # given
    body = approved(request())
    change(body)

    # when
    result = prepare(body)

    # then
    assert result.approved_terms is None and result.block_reason


def test_doc03_ac39_confirmed_and_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    """확인 표시만 바꾸면 인정하고 1시간이 되면 거부한다."""
    # given
    issued = tokens.now()
    monkeypatch.setattr(tokens, "now", lambda: issued)
    body = approved(request())
    body["contract"]["deposit"]["confirmed"] = True

    # when
    monkeypatch.setattr(tokens, "now", lambda: issued + tokens.HOUR - 1)
    before = prepare(body)
    monkeypatch.setattr(tokens, "now", lambda: issued + tokens.HOUR)
    after = prepare(body)

    # then
    assert before.approved_terms
    assert after.approved_terms is None and "승인" in after.block_reason


def _signed_data(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """서명 함수에 전달된 값을 모은다."""
    seen: list[str] = []
    original = tokens._mac

    def spy(purpose: str, data: object, expires: int) -> str:
        seen.append(str(data))
        return original(purpose, data, expires)

    monkeypatch.setattr(tokens, "_mac", spy)
    return seen


def test_doc03_ac42_unreviewed_request_is_processed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """/review를 건너뛴 값도 같은 검증을 거친다."""
    # given
    body = approved(request())
    set_terms(body, "010-1234-5678")
    body["contract"]["landlords"][0]["name"]["value"] = "홍길동 010-1234-5678"
    body["registry"]["mortgages"]["value"][0]["status"] = {
        "value": "UNKNOWN",
        "confirmed": True,
    }

    # when
    result = prepare(body)
    data = review({k: v for k, v in body.items() if k != "approval"})

    # then
    assert result.contract.special_terms.value[0].text == "[전화번호]"
    assert result.contract.landlords[0].name.value is None
    assert result.identity_matches[0].result == "확인 불가"
    reasons = {p.path: p.reason for p in result.pending_fields}
    assert reasons["registry.mortgages[mortgage-1].status"] == "unknown"
    assert result.approved_terms is None
    assert result.contract.model_dump(mode="json") == data["contract"]
    assert result.registry.model_dump(mode="json") == data["registry"]


def test_doc03_ac47_unreviewed_phrase_removal(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """추가 문구의 번호를 분석 준비에서도 가리고 승인을 인정하지 않는다."""
    # given
    caplog.set_level(logging.DEBUG)
    body = approved(set_terms(request(), "010_1234_5678"))
    body["contract"]["special_terms"]["confirmed"] = True
    body["extra_phrases"] = ["010-1234-5678"]
    seen = _signed_data(monkeypatch)

    # when
    result = prepare(body)
    data = review({k: v for k, v in body.items() if k != "approval"})

    # then
    assert result.contract.special_terms.value[0].text == "[전화번호]"
    assert result.contract.special_terms.confirmed is False
    assert result.approved_terms is None
    assert result.contract.model_dump(mode="json") == data["contract"]
    assert [p.model_dump() for p in result.pending_fields] == data["pending_fields"]
    everything = str(result) + str(data) + caplog.text + "".join(seen)
    assert "1234_5678" not in everything and "1234-5678" not in everything


def _identifiers() -> int:
    gc.collect()
    return sum(
        isinstance(o, (LandlordIdentifier, OwnerIdentifier)) for o in gc.get_objects()
    )


@pytest.mark.parametrize("broken", [None, "structure_registry", "compare"])
def test_doc03_ac8_numbers_are_discarded(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture,
    broken: str | None,
) -> None:
    """성공과 실패 모두 식별 객체와 번호, 예외 메시지가 남지 않는다."""
    # given
    files = contract_pdf(), registry_pdf()
    caplog.set_level(logging.DEBUG)

    def fail(*args: object) -> None:
        raise ValueError("비밀특약 800101")

    if broken:
        target = identity if broken == "compare" else extraction
        monkeypatch.setattr(target, broken, fail)
    before = _identifiers()

    # when
    response = upload(*files)

    # then
    data = response.json()["data"]
    assert _identifiers() == before
    logged = response.text + caplog.text + "".join(capfd.readouterr())
    assert "800101" not in logged and "비밀특약" not in logged
    failed = broken == "structure_registry"
    assert data["registry"]["status"] == ("failed" if failed else "success")
    if broken:
        assert data["identity_matches"][0]["result"] == "확인 불가"


def test_doc03_ac35_tokens_hold_no_personal_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """서명 대상에 번호가 없고 토큰에는 만료 시각과 서명만 있다."""
    # given
    seen = _signed_data(monkeypatch)

    # when
    data = upload(contract_pdf(), registry_pdf()).json()["data"]
    body = approved(request())

    # then
    assert seen and not any(n in "".join(seen) for n in ("800101", "900202"))
    for token in (
        data["identity_matches"][0]["token"],
        data["masking_state"]["token"],
        body["approval"]["token"],
    ):
        expires, mac = token.split(".")
        assert expires.isdigit() and len(mac) == 64 and int(mac, 16) >= 0


def test_doc03_ac23_nothing_is_logged_or_stored(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture,
) -> None:
    """성공과 실패에서 로그, 파일, DB를 쓰지 않는다."""
    # given
    body = set_terms(request(), "비밀특약 010-1234-5678 홍길동")
    files = contract_pdf(), registry_pdf()
    caplog.set_level(logging.DEBUG)

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("사용 금지")

    monkeypatch.setattr(engine, "connect", forbidden)
    monkeypatch.setattr(tempfile, "mkstemp", forbidden)
    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", forbidden)

    def fail(*args: object) -> None:
        raise ValueError("비밀특약 010-1234-5678")

    # when
    assert upload(*files).status_code == 200
    assert client.post("/review", json=body).status_code == 200
    body["contract"]["deposit"]["value"] = "비밀특약"
    assert client.post("/review", json=body).status_code == 422
    assert upload(b"bad 010-1234-5678").status_code == 415
    body["contract"]["deposit"]["value"] = 1
    monkeypatch.setattr("backend.document.review.service.sanitize", fail)
    crashed = client.post("/review", json=body)

    # then
    assert crashed.status_code == 500
    logged = crashed.text + caplog.text + "".join(capfd.readouterr())
    assert not any(secret in logged for secret in SECRETS)
