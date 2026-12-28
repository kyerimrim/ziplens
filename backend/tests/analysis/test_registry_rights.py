"""ANL-02 권리, 말소, 목록 값, 요약 대조."""

import pytest

from backend.analysis.registry import structure_registry
from backend.document.schemas import ExtractedDocument, PageText
from backend.tests.analysis.registry_samples import (
    DISPLAY,
    EULGU,
    GAPGU,
    fields_of,
    owner_names,
    registry_lines,
    statuses,
    summary_of,
)


def mortgage(rank: int | str, amount: str = "금10,000,000원") -> str:
    """근저당권 설정 등기 한 줄을 만든다."""
    return f"{rank} 근저당권설정 2020년1월1일 제{rank}호 설정계약 채권최고액 {amount}"


def right(rank: int | str, purpose: str) -> str:
    """등기 한 줄을 만든다."""
    return f"{rank} {purpose} 2021년1월1일 제9{rank}호"


def pages_of(*pages: str | None) -> ExtractedDocument:
    """None은 읽지 못한 페이지인 가상 문서를 만든다."""
    return ExtractedDocument(
        pages=[
            PageText(
                page_number=n,
                text=text or "",
                method="text",
                readable=text is not None,
            )
            for n, text in enumerate(pages, 1)
        ]
    )


def test_anl02_ac3_entry_continues_across_pages() -> None:
    """쪽이 바뀌어도 한 권리로 읽고 반복 문구와 공동담보목록은 빼낸다."""
    # given
    first = "\n".join(
        registry_lines(eulgu=["1 근저당권설정 2020년1월2일 제300호 설정계약"])[:-1]
    )
    second = f"""{DISPLAY}
고유번호 1146-2015-000001
열람일시 : 2026년12월28일 10시20분30초
1/2
순위번호 등 기 목 적 접 수 등 기 원 인 권리자 및 기타사항
채권최고액 금120,000,000원
근저당권자 주식회사가상은행
【 공 동 담 보 목 록 】
1 근저당권설정 다른 부동산"""

    # when
    mortgages = structure_registry(pages_of(first, second)).fields.mortgages

    # then
    assert len(mortgages.value) == 1
    assert mortgages.value[0].max_claim_amount.value == 120_000_000
    source = mortgages.value[0].status.source_text
    for noise in ("고유번호", "열람일시", "1/2", "순위번호", "집합건물"):
        assert noise not in source


def test_anl02_ac3_old_number_and_two_entries_in_one_rank() -> None:
    """옛 번호는 건너뛰고 한 칸의 등기목적은 각각 본다."""
    # when
    old = fields_of(eulgu=["1", "(전 2)", "근저당권설정", "채권최고액 금1,000,000원"])
    trust = fields_of(
        gapgu=[*GAPGU[:2], right(3, "소유권이전"), "수탁자 이영희", "신탁 신탁원부"]
    )

    # then
    assert [(m.kind, m.rank_number) for m in old.mortgages.value] == [("근저당권", "1")]
    assert [(r.kind, r.rank_number) for r in trust.gapgu_restrictions.value] == [
        ("신탁", "3")
    ]


def test_anl02_ac10_right_kinds() -> None:
    """권리의 종류를 정하고 소유권·말소·변경 등기는 담지 않는다."""
    # given
    gapgu = [
        *GAPGU[:2],
        right(2, "압류"),
        right(3, "가압류"),
        right(4, "가처분"),
        right(5, "소유권이전청구권가등기"),
        right(6, "임의경매개시결정"),
        right(7, "강제경매개시결정"),
        right(8, "신탁"),
        right(9, "2번압류등기말소"),
    ]
    eulgu = [
        mortgage(1),
        right(2, "저당권설정"),
        right(3, "전세권설정"),
        right(4, "주택임차권"),
        right(5, "지상권설정"),
        right(6, "전세권근저당권설정"),
        right(7, "1번근저당권변경"),
    ]

    # when
    fields = fields_of(gapgu=gapgu, eulgu=eulgu)

    # then
    assert [r.kind for r in fields.gapgu_restrictions.value] == [
        "압류",
        "가압류",
        "가처분",
        "가등기",
        "경매개시결정",
        "경매개시결정",
        "신탁",
    ]
    assert [m.kind for m in fields.mortgages.value] == ["근저당권", "저당권"]
    assert [r.kind for r in fields.eulgu_restrictions.value] == [
        "전세권",
        "임차권",
        "기타",
        "기타",
    ]


def test_anl02_ac11_max_claim_amount() -> None:
    """채권최고액은 말소되지 않은 마지막 금액이다."""
    # given
    changed = [
        mortgage(1, "금120,000,000원"),
        right("1-1", "1번근저당권변경"),
        "채권최고액 금100,000,000원",
    ]
    others = [
        mortgage(1, "금120,000,000원"),
        right(2, "근저당권설정"),
        mortgage(3, "금 미정"),
        right(4, "저당권설정") + " 채권액 금5,000,000원",
    ]

    # when
    amounts = fields_of(eulgu=others).mortgages.value
    after = fields_of(eulgu=changed).mortgages.value
    undone = fields_of(
        eulgu=[*changed, right(2, "1-1번근저당권변경등기말소")]
    ).mortgages.value

    # then
    assert amounts[0].max_claim_amount.value == 120_000_000
    assert after[0].max_claim_amount.value == 100_000_000
    assert undone[0].max_claim_amount.value == 120_000_000
    missing, wrong = amounts[1].max_claim_amount, amounts[2].max_claim_amount
    assert (missing.value, missing.source_text) == (None, None)
    assert wrong.value is None and "미정" in wrong.source_text
    assert amounts[3].max_claim_amount is None


def test_anl02_ac12_cancel_within_section() -> None:
    """말소는 같은 구의 번호와 종류가 맞는 등기에만 적용한다."""
    # given
    eulgu = [mortgage(2), mortgage(3), mortgage(13)]

    # when
    one = fields_of(
        gapgu=[*GAPGU[:2], right(3, "가압류")],
        eulgu=[*eulgu, right(14, "3번근저당권설정등기말소")],
    )
    two = fields_of(eulgu=[*eulgu, right(14, "2번, 3번근저당권설정등기말소")])

    # then
    assert statuses(one.mortgages.value) == [
        ("2", "ACTIVE"),
        ("3", "CANCELLED"),
        ("13", "ACTIVE"),
    ]
    assert statuses(one.gapgu_restrictions.value) == [("3", "ACTIVE")]
    assert [s for _, s in statuses(two.mortgages.value)] == [
        "CANCELLED",
        "CANCELLED",
        "ACTIVE",
    ]


def test_anl02_ac13_partial_restored_and_related() -> None:
    """일부말소, 부기 말소, 말소회복, 주등기 말소의 관련 권리를 구분한다."""
    # when
    partial = fields_of(eulgu=[mortgage(1), right(2, "1번근저당권일부말소")])
    child = fields_of(
        eulgu=[
            mortgage(3),
            right("3-1", "3번근저당권변경"),
            right(4, "3-1번근저당권변경등기말소"),
        ]
    )
    restored = fields_of(
        eulgu=[
            mortgage(1),
            right(2, "1번근저당권설정등기말소"),
            right(3, "1번근저당권설정등기말소회복"),
        ]
    )
    terminated = fields_of(eulgu=[mortgage(1), right(2, "전세권설정") + " 해지"])
    related = [
        mortgage(1),
        right("1-1", "1번근저당권부채권압류"),
        right(2, "1번근저당권설정등기말소"),
    ]
    orphan = fields_of(eulgu=related)
    both = fields_of(eulgu=[*related, right(3, "1-1번근저당권부채권압류등기말소")])

    # then
    first = partial.mortgages.value[0]
    assert (first.status.value, first.partially_cancelled) == ("ACTIVE", True)
    assert statuses(child.mortgages.value) == [("3", "ACTIVE")]
    assert not child.mortgages.value[0].partially_cancelled
    status = restored.mortgages.value[0].status
    assert (status.value, status.confidence) == ("ACTIVE", "low")
    assert statuses(terminated.mortgages.value) == [("1", "ACTIVE")]
    assert statuses(orphan.mortgages.value) == [("1", "CANCELLED")]
    attached = orphan.eulgu_restrictions.value[0].status
    assert (attached.value, attached.confidence) == ("UNKNOWN", "low")
    assert "1번근저당권설정등기말소" in attached.source_text
    assert statuses(both.eulgu_restrictions.value) == [("1-1", "CANCELLED")]


def test_anl02_ac14_unclear_cancel_is_unknown() -> None:
    """말소 대상을 알 수 없으면 추측해서 말소하지 않는다."""
    # when
    no_number = fields_of(
        eulgu=[
            mortgage(1),
            mortgage(2),
            right(3, "전세권설정"),
            right(4, "?번근저당권설정등기말소"),
        ]
    )
    wrong_kind = fields_of(
        gapgu=[*GAPGU[:2], right(3, "가압류"), right(4, "3번압류등기말소")]
    )
    cut_off = fields_of(eulgu=[mortgage(3), right(4, "3번근저당권설정등")])
    executed = fields_of(
        gapgu=[
            *GAPGU[:2],
            right(2, "소유권이전청구권가등기"),
            right(2, "소유권이전"),
            "소유자 이영희",
        ]
    )
    same_cell = fields_of(
        gapgu=[
            *GAPGU[:2],
            right(2, "소유권이전청구권가등기"),
            "소유권이전",
            "소유자 이영희",
        ]
    )

    # then
    assert [s for _, s in statuses(no_number.mortgages.value)] == ["UNKNOWN"] * 2
    assert no_number.mortgages.value[0].status.confidence == "low"
    assert statuses(no_number.eulgu_restrictions.value) == [("3", "ACTIVE")]
    assert statuses(wrong_kind.gapgu_restrictions.value) == [("3", "UNKNOWN")]
    assert statuses(cut_off.mortgages.value) == [("3", "UNKNOWN")]
    for fields in (executed, same_cell):
        assert statuses(fields.gapgu_restrictions.value) == [("2", "UNKNOWN")]
        assert owner_names(fields) == ["이영희"]


@pytest.mark.parametrize(
    ("eulgu", "summary", "expected"),
    [
        (["기록사항 없음"], None, []),
        ([right(1, "전세권설정")], None, []),
        (None, summary_of(), []),
        (None, None, None),
        ([], None, None),
    ],
)
def test_anl02_ac18_empty_or_none_lists(
    eulgu: list[str] | None, summary: list[str] | None, expected: list | None
) -> None:
    """권리가 없는 것과 추출 실패를 구분한다."""
    # when
    fields = fields_of(eulgu=eulgu, summary=summary)

    # then
    assert fields.mortgages.value == expected


def test_anl02_ac19_missing_rank_lowers_list() -> None:
    """말소사항 포함인데 순위번호가 빠지면 목록을 low로 둔다."""
    # given
    eulgu = [mortgage(1), mortgage(3)]

    # when
    full = fields_of(eulgu=eulgu)
    current = fields_of(eulgu=eulgu, header="등기사항전부증명서(현재 유효사항)")

    # then
    assert full.mortgages.confidence == "low"
    assert full.eulgu_restrictions.value is None
    assert current.mortgages.confidence == "high"


def test_anl02_ac15_unreadable_pages() -> None:
    """읽지 못한 페이지에 말소가 있을 수 있으면 확정하지 않는다."""
    # given
    lines = registry_lines(eulgu=[mortgage(1)])[:-1]
    document = pages_of("\n".join(lines), None, mortgage(2))

    # when
    fields = structure_registry(document).fields
    gapgu_cut = structure_registry(
        pages_of("\n".join(registry_lines(eulgu=None)[:-1]), None)
    ).fields
    nothing = structure_registry(pages_of(None, None)).fields

    # then
    assert statuses(fields.mortgages.value) == [("1", "UNKNOWN"), ("2", "ACTIVE")]
    assert fields.mortgages.confidence == "low"
    assert fields.unreadable_pages == [2]
    owners = gapgu_cut.owners
    owner = owners.value[0]
    assert (owner.name.value, owners.confidence) == ("김철수", "low")
    assert owner.name.confidence == owner.address.confidence == "low"
    assert nothing.owners.value is None
    assert nothing.mortgages.value is None
    assert nothing.gapgu_restrictions.value is None


LIEN = "2 가압류 2021년5월1일 청구금액 금5,000,000원 김철수"
MORTGAGE_ROW = "1 근저당권설정 2020년1월2일 채권최고액 금120,000,000원 김철수"
LEASE_ROW = "2 전세권설정 2022년2월2일 전세금 금200,000,000원 김철수"


def test_anl02_ac16_summary_status_mismatch() -> None:
    """본문과 요약의 상태가 다르면 UNKNOWN이다."""
    # when
    same = fields_of(summary=summary_of([LIEN], [MORTGAGE_ROW, LEASE_ROW]))
    absent = fields_of(summary=summary_of([LIEN], [LEASE_ROW]))
    listed = fields_of(
        eulgu=[*EULGU, right(3, "1번근저당권설정등기말소")],
        summary=summary_of([LIEN], [MORTGAGE_ROW, LEASE_ROW]),
    )
    only = fields_of(
        summary=summary_of(
            [LIEN], [MORTGAGE_ROW, LEASE_ROW, "5 근저당권설정 채권최고액 금7,000,000원"]
        )
    )

    # then
    status = same.mortgages.value[0].status
    assert (status.value, status.confidence) == ("ACTIVE", "high")
    for fields, texts in (
        (absent, ("120,000,000",)),
        (listed, ("1번근저당권설정등기말소", "2020년1월2일 채권최고액")),
    ):
        status = fields.mortgages.value[0].status
        assert (status.value, status.confidence) == ("UNKNOWN", "low")
        assert all(text in status.source_text for text in texts)
    added = only.mortgages.value[-1]
    assert (added.rank_number, added.status.value) == ("5", "UNKNOWN")
    assert "7,000,000" in added.status.source_text


def test_anl02_ac17_summary_does_not_lower_confidence() -> None:
    """요약이 없거나 끊겼으면 상태를 바꾸지 않는다."""
    # given
    body = "\n".join(registry_lines(summary=summary_of([LIEN], []))[:-1])

    # when
    none = fields_of()
    cut = structure_registry(pages_of(body, None, LEASE_ROW)).fields
    trust = fields_of(
        gapgu=[*GAPGU, right(3, "신탁")], summary=summary_of([LIEN], EULGU_ROWS)
    )
    amount = fields_of(
        summary=summary_of(
            [LIEN], [MORTGAGE_ROW.replace("120,000,000", "90,000,000"), LEASE_ROW]
        )
    ).mortgages.value[0]

    # then
    for fields in (none, cut):
        status = fields.mortgages.value[0].status
        assert (status.value, status.confidence) == ("ACTIVE", "high")
    trust_status = trust.gapgu_restrictions.value[-1].status
    assert (trust_status.value, trust_status.confidence) == ("ACTIVE", "high")
    field = amount.max_claim_amount
    assert (field.value, field.confidence) == (None, "low")
    assert "90,000,000" in field.source_text and "120,000,000" in field.source_text


EULGU_ROWS = [MORTGAGE_ROW, LEASE_ROW]


def test_anl02_ac25_summary_identification() -> None:
    """구, 순위번호, 종류로 식별하고 확정할 수 없으면 모두 UNKNOWN이다."""
    # when
    amount = fields_of(
        summary=summary_of(
            [LIEN], [MORTGAGE_ROW.replace("120,000,000", "90,000,000"), LEASE_ROW]
        )
    )
    kind = fields_of(
        gapgu=[*GAPGU[:2], right(3, "가압류")],
        eulgu=["기록사항 없음"],
        summary=summary_of(["3 압류 2021년1월1일"]),
    )
    number = fields_of(
        eulgu=[mortgage(1), mortgage(2)],
        summary=summary_of([], [mortgage(1), "근저당권설정 채권최고액 금10,000,000원"]),
    )
    sections = fields_of(
        gapgu=[*GAPGU[:2], right(2, "압류")],
        eulgu=[mortgage(2)],
        summary=summary_of(["2 압류 2021년1월1일"], [mortgage(2)]),
    )

    # then
    first = amount.mortgages.value[0]
    assert first.status.value == "ACTIVE"
    assert first.max_claim_amount.value is None
    assert statuses(kind.gapgu_restrictions.value) == [("3", "UNKNOWN")]
    assert statuses(number.mortgages.value) == [("1", "ACTIVE"), ("2", "UNKNOWN")]
    for rights in (sections.gapgu_restrictions.value, sections.mortgages.value):
        assert (rights[0].status.value, rights[0].status.confidence) == (
            "ACTIVE",
            "high",
        )


def test_anl02_ac16_summary_change_row_is_same_right() -> None:
    """요약의 변경등기는 주등기와 같은 권리로 보고 바뀐 금액을 비교한다."""
    # given
    change = [right("1-1", "1번근저당권변경"), "채권최고액 금9,000,000원"]
    rows = [mortgage(1), *change]

    # when
    first = fields_of(
        eulgu=[mortgage(1), *change], summary=summary_of([], rows)
    ).mortgages.value[0]

    # then
    assert (first.status.value, first.status.confidence) == ("ACTIVE", "high")
    assert first.max_claim_amount.value == 9_000_000
