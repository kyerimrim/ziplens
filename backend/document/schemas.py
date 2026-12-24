from typing import Literal

from pydantic import BaseModel, Field


class PageText(BaseModel):
    """페이지 하나에서 추출한 텍스트. 마스킹 전 원문이다."""

    page_number: int = Field(ge=1)
    text: str
    method: Literal["text", "ocr"]
    readable: bool


class ExtractedDocument(BaseModel):
    """문서 1건의 추출 결과. 페이지 순서대로 담는다."""

    pages: list[PageText] = Field(min_length=1)


class MaskedPage(BaseModel):
    """개인정보를 가린 페이지 하나."""

    page_number: int = Field(ge=1)
    text: str
    readable: bool


class PiiDetection(BaseModel):
    """탐지한 개인정보의 종류와 위치. 원문 값은 담지 않는다."""

    kind: Literal[
        "resident_number",
        "birth_date",
        "phone",
        "email",
        "account",
        "residence_address",
    ]
    page_number: int = Field(ge=1)
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class MaskedDocument(BaseModel):
    """검토용으로 마스킹한 문서 1건."""

    pages: list[MaskedPage]
    detections: list[PiiDetection]
