import logging

import pytest

from backend.document.review import phrases, service
from backend.document.review.schemas import AnalyzeRequest
from backend.tests.document.review_samples import (
    approved,
    client,
    contract_pdf,
    extracted,
    registry_pdf,
    request,
    request_of,
    review,
    reviewed,
    set_terms,
    upload,
)

E10_NAMES = "이름 정보가 없어"


def prepare(body: dict) -> object:
    """분석 준비 함수를 호출한다."""
    return service.prepare_analysis(AnalyzeRequest.model_validate(body))


def _texts(data: dict) -> list[str]:
    """미리보기의 특약 글만 돌려준다."""
    return [t["text"] for t in data["preview"]["terms"]]


def test_doc03_ac18_preview_masks_names_addresses_and_phrases() -> None:
    """이름, 주소, 추가 문구를 가리고 특약이 없으면 둘 다 None이다."""
    # given
    body = set_terms(
        request(extra_phrases=["가상 상가"]),
        "홍길동과 김임차는 합의한다",
        "서울특별시 강남구 가상로 12 202호를 인도한다",
        "서울특별시 서초구 가상대로 34 및 가상 상가",
    )

    # when
    data = review(body)
    empty = review(set_terms(request()))
    body["contract"]["special_terms"]["value"] = None
    missing = review(body)

    # then
    texts = _texts(data)
    assert [t["number"] for t in data["preview"]["terms"]] == [1, 2, 3]
    assert not any(v in " ".join(texts) for v in ("홍길동", "김임차", "가상"))
    assert "[가림]" in texts[2]
    for result in (empty, missing):
        assert (result["preview"], result["preview_error"]) == (None, None)


@pytest.mark.parametrize(
    ("terms", "message"),
    [
        (["연락처 010-1234", "-5678"], "가리지 못한 개인정보"),
        (["임대인 홍길", "동은 수리한다"], "두 특약에 걸쳐"),
    ],
)
def test_doc03_ac19_preview_blocks(terms: list[str], message: str) -> None:
    """두 특약에 걸친 개인정보가 있으면 미리보기를 만들지 않는다."""
    # when
    data = review(set_terms(request(), *terms))

    # then
    assert data["preview"] is None and message in data["preview_error"]
    assert "5678" not in data["preview_error"]
    assert data["pending_fields"]


def test_doc03_ac19_no_current_names() -> None:
    """지금 값에 이름이 하나도 없으면 후보가 있어도 차단한다."""
    # given
    body = request()
    for group in ("landlords", "tenants", "agents"):
        for person in body["contract"][group]:
            person["name"]["value"] = None
    body["registry"]["owners"]["value"] = None

    # when
    data = review(body)

    # then
    assert data["preview"] is None and E10_NAMES in data["preview_error"]


def test_doc03_ac36_old_values_stay_masked() -> None:
    """고치거나 지운 이름과 주소도 계속 가린다."""
    # given
    body = request()
    name = body["contract"]["landlords"][0]["name"]
    name["value"] = "김철수"
    body = reviewed(set_terms(body, "김철수는 서울특별시 서초구 가상대로 34에서 산다"))

    for value in ("홍길동", "이영희", None):
        # when
        if value:
            body["contract"]["landlords"][0]["name"]["value"] = value
            body["contract"]["landlords"][0]["address"]["value"] = "가상시 새로 1"
        else:
            body["contract"]["landlords"] = []
        data = review(body)
        body = reviewed(body)

        # then
        assert _texts(data)[0].startswith("[이름]는 [주소]")


def test_doc03_ac37_candidate_merge() -> None:
    """공백만 다른 이름은 하나, 짧거나 비운 이름은 넣지 않는다."""
    # given
    body = request()
    before = set(body["masking_states"][0]["names"])
    tenants = body["contract"]["tenants"]
    for number, value in enumerate(["홍 길 동", "박", "최 010-1234-5678"], start=2):
        tenants.append({"party_id": f"tenant-{number}", "name": {"value": value}})

    # when
    names = review(body)["masking_state"]["names"]
    old = upload(registry=registry_pdf(owner="최지우")).json()["data"]
    new = upload(registry=registry_pdf()).json()["data"]
    contract = body["contract"]
    merged = request_of(old)
    merged.update(
        contract=contract,
        registry=new["registry"]["fields"],
        contract_extraction_id=body["contract_extraction_id"],
        registry_extraction_id=new["extraction_id"],
        masking_states=[body["masking_states"][0], new["masking_state"]],
    )
    previous = review(merged)["masking_state"]
    together = upload(contract_pdf(), registry_pdf()).json()["data"]

    # then
    assert set(names) == before
    assert "홍길동" in previous["names"]
    assert "최지우" not in together["masking_state"]["names"]


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b["masking_states"][0]["names"].pop(),
        lambda b: b.update(masking_states=[]),
        lambda b: b.update(registry_extraction_id="new"),
    ],
)
def test_doc03_ac38_untrusted_candidates_block(change: object) -> None:
    """서명이 틀리거나 현재 문서의 후보가 없으면 E14다."""
    # given
    body = request()
    change(body)

    # when
    data = review(body)
    result = prepare(body)

    # then
    assert data["masking_state"] is None and data["preview"] is None
    assert data["preview_error"].startswith("가릴 정보를 확인할 수 없어")
    assert result.block_reason == data["preview_error"]
    assert result.pending_fields


def test_doc03_ac38_overflow_stays_blocked() -> None:
    """후보가 100개를 넘으면 다음 요청에서도 차단한다."""
    # given
    body = request()
    body["contract"]["tenants"] = [
        {"party_id": f"tenant-{n}", "name": {"value": f"가상{n}"}} for n in range(100)
    ]

    # when
    first = review(body)
    second = review(reviewed(body))

    # then
    for data in (first, second):
        assert data["masking_state"]["overflow"] is True
        assert "너무 많아" in data["preview_error"]


def test_doc03_ac40_phrases_with_pii_are_dropped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """개인정보가 든 문구는 빼고 다른 수정은 유지한다."""
    # given
    caplog.set_level(logging.DEBUG)
    body = set_terms(
        request(extra_phrases=["010-1234-5678", "홍길동 900101-1234567", "가상 상가"]),
        "연락은 010-1234-5678로 한다",
    )
    body["contract"]["deposit"]["value"] = 5

    # when
    data = review(body)

    # then
    assert data["extra_phrases"] == ["가상 상가"]
    assert data["excluded_phrase_count"] == 2
    assert data["contract"]["deposit"]["value"] == 5
    assert "[전화번호]" in _texts(data)[0]
    for number in ("010-1234-5678", "900101-1234567"):
        assert number not in str(data) + caplog.text


def test_doc03_ac41_variants_are_removed() -> None:
    """변형된 표기와 두 특약에 걸친 번호도 가리고 금액은 둔다."""
    # given
    amount = "보증금 1,010,123,456,780원"
    body = set_terms(request(), "전화 010_1234_5678", "메일 hong @ test.com", amount)
    body["contract"]["special_terms"].update(
        source_text="010_1234_5678 hong @ test.com", confirmed=True
    )
    old = approved(body)
    extra = {**old, "extra_phrases": ["010-1234-5678", "hong@test.com"]}
    del extra["approval"]

    # when
    data = review(extra)
    stale = prepare({**reviewed(extra), "approval": old["approval"]})
    later = reviewed(extra)
    later["contract"]["special_terms"]["value"][0]["text"] += " 요망"
    again = review(later)
    split = review(
        set_terms(request(extra_phrases=["010-1234-5678"]), "번호 010_12", "34_5678 끝")
    )

    # then
    terms = data["contract"]["special_terms"]
    assert [t["text"] for t in terms["value"]] == [
        "전화 [전화번호]",
        "메일 [이메일]",
        amount,
    ]
    assert terms["source_text"] == "[전화번호] [이메일]"
    assert terms["confirmed"] is False and data["preview"]
    assert stale.approved_terms is None
    for result in (data, again):
        assert "5678" not in str(result["preview"]) and "hong" not in str(result)
    assert [t["text"] for t in split["contract"]["special_terms"]["value"]] == [
        "번호 [전화번호]",
        "[전화번호] 끝",
    ]


def test_doc03_ac46_removal_failure_blocks_until_reextract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """가리기에 실패하면 후보를 초기화할 때까지 차단한다."""
    # given
    body = set_terms(request(extra_phrases=["010-1234-5678"]), "010_1234_5678")

    def fail(*args: object) -> None:
        raise ValueError("010_1234_5678")

    monkeypatch.setattr(phrases, "_replace", fail)

    # when
    data = review(body)
    failed = reviewed(body)
    monkeypatch.undo()
    set_terms(failed, "아무 말")
    later = review(failed)
    fresh = review(set_terms(request(), "아무 말"))
    tampered = dict(failed["masking_states"][0], removal_failed=False)

    # then
    assert data["masking_state"]["removal_failed"] is True
    assert "가리지 못한" in data["preview_error"]
    assert later["preview"] is None and "가리지 못한" in later["preview_error"]
    assert "가리지 못한" in prepare(failed).block_reason
    assert fresh["preview"]
    assert review({**failed, "masking_states": [tampered]})["masking_state"] is None


def test_doc03_ac17_pending_is_recomputed() -> None:
    """확인하지 않은 값이 있어도 통과하고 두 결과의 보류가 같다."""
    # given
    body = request()

    # when
    data = review(body)
    result = prepare(body)

    # then
    assert [p.model_dump() for p in result.pending_fields] == data["pending_fields"]
    assert "pending_fields" not in AnalyzeRequest.model_fields


def test_doc03_ac20_approved_terms() -> None:
    """미리보기를 그대로 승인하면 특약을 돌려준다."""
    # given
    body = approved(request())

    # when
    result = prepare(body)

    # then
    assert [t.model_dump() for t in result.approved_terms] == body["approval"]["terms"]
    assert result.block_reason is None


def _terms(body: dict) -> list[dict]:
    """요청의 특약 목록을 돌려준다."""
    return body["contract"]["special_terms"]["value"]


STALE = "승인한 뒤"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda b: b.update(approval=None), "승인하지 않았습니다"),
        (lambda b: _terms(b)[0].update(text=_terms(b)[0]["text"] + "."), STALE),
        (lambda b: _terms(b).append({"number": 3, "text": "추가"}), STALE),
        (
            lambda b: set_terms(b, *[t["text"] for t in reversed(_terms(b))]),
            STALE,
        ),
        (lambda b: b["approval"]["terms"][0].update(text="홍길동"), STALE),
        (lambda b: set_terms(b, "010-1234", "-5678"), "가리지 못한"),
        (lambda b: set_terms(b), "점검할 특약이 없습니다."),
    ],
)
def test_doc03_ac21_block_reasons(change: object, reason: str) -> None:
    """승인이 맞지 않으면 특약 없이 사유 하나만 돌려준다."""
    # given
    body = approved(request())
    change(body)

    # when
    result = prepare(body)

    # then
    assert result.approved_terms is None and reason in result.block_reason
    assert result.pending_fields


def test_doc03_ac38_old_candidates_are_accepted() -> None:
    """예전 후보를 그대로 보내면 받아들이되 지금 이름은 후보에 있다."""
    # given
    body = request()
    old = extracted()["masking_state"]
    body["contract"]["landlords"][0]["name"]["value"] = "새이름"

    # when
    data = review({**body, "masking_states": [old]})

    # then
    assert "새이름" in data["masking_state"]["names"]
    assert client.post("/review", json=body).status_code == 200
