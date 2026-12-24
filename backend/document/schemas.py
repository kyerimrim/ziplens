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
