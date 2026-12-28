"""분석 테스트가 함께 쓰는 헬퍼."""

import pymupdf
from pydantic import BaseModel

from backend.analysis.schemas import Field
from backend.document.schemas import ExtractedDocument, PageText


def make_document(*texts: str) -> ExtractedDocument:
    """텍스트마다 한 페이지인 가상 문서를 만든다."""
    return ExtractedDocument(
        pages=[
            PageText(page_number=number, text=text, method="text", readable=True)
            for number, text in enumerate(texts, start=1)
        ]
    )


def assert_missing(field: Field) -> None:
    """항목을 찾지 못한 상태인지 확인한다."""
    assert (field.value, field.source_text, field.confidence) == (None, None, "low")
    assert field.confirmed is False


def all_strings(value: object) -> list[str]:
    """중첩된 모델과 목록까지 모든 문자열을 모은다."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, BaseModel):
        value = [getattr(value, name) for name in type(value).model_fields]
    if isinstance(value, list):
        return [text for item in value for text in all_strings(item)]
    return []


def make_pdf(pages: list[list[str]]) -> bytes:
    """줄마다 한 줄씩 적은 텍스트 PDF를 만든다."""
    with pymupdf.open() as pdf:
        for lines in pages:
            page = pdf.new_page()
            for number, line in enumerate(lines):
                page.insert_text(
                    (40, 30 + number * 18), line, fontname="korea", fontsize=9
                )
        return pdf.tobytes()
