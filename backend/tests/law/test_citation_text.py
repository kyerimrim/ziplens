import time

import pytest

from backend.law import service
from backend.law.citation_text import find_text_issues
from backend.law.citations import verify_citations
from backend.law.schemas import Citation, CitationRequest
from backend.tests.law import fakes

ACT_KEY = (fakes.ACT, 3, 0)
CIVIL_KEY = (fakes.CIVIL, 623, 0)
# 검증된 주택임대차보호법 제3조(항 6개)와 민법 제623조(항 없음).
VERIFIED = {ACT_KEY: {1, 2, 3, 4, 5, 6}, CIVIL_KEY: set()}
UNVERIFIED = ["UNVERIFIED_ARTICLE"]
UNKNOWN = ["UNKNOWN_SOURCE"]
NO_PARAGRAPH = ["PARAGRAPH_NOT_FOUND"]


def check(cases: list[str], expected: list[str], verified: dict = VERIFIED) -> None:
    """본문마다 문제 목록이 같은지 확인한다."""
    assert {c: find_text_issues(c, verified) for c in cases} == {
        c: expected for c in cases
    }


def test_law02_ac7_verified_text_passes() -> None:
    """검증된 조문, 금액, 조문 없는 본문은 문제가 없다."""
    # when / then
    check(
        [
            "민법 제623조",
            "「민법」 623조",
            "주임법 제3조",
            "민법 제623조와 주택임대차보호법 제3조 제1항",
            "민법의 제623조",
            "",
            "보증금은 3조 원",
            "3조 5천억 원",
            "3조원 규모",
            "민법 제623조, 3조 원",
            "계약 전에 확인하세요.",
        ],
        [],
    )
    check(["민법 3조 원칙"], UNVERIFIED)


@pytest.mark.parametrize(
    "text",
    [
        "민법 제750조",
        "민법 제618조",
        "민법 제623조 및 제750조",
        "민법 제623조와 제750조",
    ],
)
def test_law02_ac8_text_needs_verified_citation(
    law_repository: fakes.FakeRepository, text: str
) -> None:
    """검증된 인용에 없는 조문은 근거에 있어도 문제다."""
    # given
    evidence = [service.find_article(fakes.CIVIL, n) for n in ("제618조", "제623조")]
    good = Citation(
        law_name=fakes.CIVIL,
        article_number="제623조",
        quote="임대인은 목적물을 임차인에게",
    )
    bad = good.model_copy(update={"quote": "원문에 없는 구절입니다"})

    # when
    def run(citations: list[Citation], body: str) -> tuple:
        """판정 상태와 본문 문제를 돌려준다."""
        result = verify_citations(
            CitationRequest(citations=citations, text=body, evidence=evidence)
        )
        return [c.status for c in result.checks], result.text_issues

    # then
    assert run([good], text) == (["VERIFIED"], UNVERIFIED)
    assert run([], "민법 제623조") == ([], UNVERIFIED)
    assert run([bad], "민법 제623조") == (["QUOTE_MISMATCH"], UNVERIFIED)


def test_law02_ac9_unknown_source_and_contract_clause() -> None:
    """출처를 모르는 조문은 문제고 계약 조항은 보지 않는다."""
    # when / then
    check(
        [
            "제3조에 따라",
            "같은 법 제3조",
            "법 제3조",
            "시행령 제8조",
            "난민법 제3조",
            "상가건물 임대차보호법 제10조",
            "형법 347조",
            "제삼조",
            "민법 제삼조",
            "같은 조 제2항",
            "민법 제2항",
        ],
        UNKNOWN,
    )
    check(["주택임대차보호법 제3조부터 제10조까지"], UNKNOWN)
    check(
        [
            "계약서 제7조",
            "임대차계약 제5조 제2항",
            "특약 제2조 및 제3조",
            "특약사항 제1항 제2호",
            "특약사항의 제1항",
            "이 문제 이 조항",
        ],
        [],
    )


def test_law02_ac17_modified_law_name() -> None:
    """앞에 붙은 글자나 수식어가 있으면 다른 법령이다."""
    # when / then
    check(
        [
            "구민법 제623조",
            "구 민법 제623조",
            "(구) 민법 제623조",
            "개정 전 민법 제623조",
            "독일 민법 제623조",
            "일본의 민법 제623조",
            "구 「민법」 제623조",
            "K민법 제623조",
        ],
        UNKNOWN,
    )
    check(["또한 민법 제623조", "요구 민법 제623조", "①민법 제623조"], [])


def test_law02_ac18_bad_numbers() -> None:
    """번호는 통째로 읽고, 잘못된 번호는 출처 불명이다."""
    # when / then
    check(
        [
            "민법 제0623조",
            "민법 제62300조",
            "민법 제1,623조",
            "민법 제623조의02",
            "민법 제623조-2",
            "주택임대차보호법 제3조의2의3",
            "주택임대차보호법 제3조 제01항",
            "주택임대차보호법 제3조①",
            "주택임대차보호법 제3조 ①",
        ],
        UNKNOWN,
    )
    check(["주택임대차보호법 제3조의2", "민법 제623조의 2가지"], UNVERIFIED)
    check(["주택임대차보호법 제3조 제10항", "민법 제623조 9항"], NO_PARAGRAPH)
    check(["민법 제６２３조"], [])
    check(["민법 제7\u200b50조"], UNVERIFIED)


def test_law02_ac10_paragraphs() -> None:
    """항은 조문의 실제 항 구조에 있어야 한다."""
    # when / then
    check(["주택임대차보호법 제3조 제6항"], [])
    check(
        [
            "주택임대차보호법 제3조 제7항",
            "주택임대차보호법 제3조 제1항 및 제9항",
            "민법 제623조 제1항",
        ],
        NO_PARAGRAPH,
    )


def test_law02_ac11_items_cases_and_order() -> None:
    """호·목과 판례는 검증 불가고 문제는 표 순서로 한 번씩 담는다."""
    # when / then
    check(
        [
            "주택임대차보호법 제3조 제1항 제1호",
            "주택임대차보호법 제3조 제1호 가목",
        ],
        ["UNVERIFIABLE_ITEM"],
    )
    check(["대법원 2020다12345", "99다1234", "2019헌바12"], ["CASE_NUMBER"])
    check(["101동 제201호", "2026년12월", "50만3000원"], [])
    check(
        ["2020다1, 제7조, 민법 제750조. " * 2],
        ["UNVERIFIED_ARTICLE", "UNKNOWN_SOURCE", "CASE_NUMBER"],
    )


def test_law02_ac19_contract_and_law_mixed() -> None:
    """표기마다 바로 앞의 출처로 따로 판정한다."""
    # when / then
    check(
        [
            "계약서 제7조는 민법 제623조에 따라",
            "민법 제623조와 계약서 제7조",
            "계약서 제7조 및 민법 제623조",
        ],
        [],
    )
    check(["계약서 제7조 및 민법 제750조"], UNVERIFIED)
    check(["민법 제623조에 따라 제7조", "계약서 제7조에 따라 제623조"], UNKNOWN)
    check(["특약 제1항 및 민법 제623조 제1항"], NO_PARAGRAPH)


@pytest.mark.parametrize(
    "text",
    [
        "9" * 20_000,
        "제" + " " * 19_999,
        *[
            (unit * 20_000)[:20_000]
            for unit in ("제1조, ", "제1항 및 ", "민 법 ", "계약서 ", "2020다")
        ],
    ],
    ids=["digits", "spaces", "articles", "paragraphs", "law", "contract", "case"],
)
def test_law02_ac21_long_text_is_fast(text: str) -> None:
    """최악의 본문도 1초 안에 끝난다."""
    # when
    start = time.perf_counter()
    find_text_issues(text, VERIFIED)

    # then
    assert time.perf_counter() - start < 1
