import pymupdf
import pytest

from backend.document.service import extract_document


def make_contract_image() -> bytes:
    """제목과 보증금 항목이 인쇄된 가상 계약서 이미지를 만든다."""
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((200, 100), "임대차계약서", fontname="korea", fontsize=24)
        page.insert_text(
            (70, 180), "보증금 금 오천만원정", fontname="korea", fontsize=14
        )
        return page.get_pixmap(dpi=200).tobytes("png")


@pytest.mark.integration
def test_doc01_ac18_real_ocr_reads_korean() -> None:
    """실제 OCR로 가상 계약서 이미지의 한글을 읽는다."""
    # given
    image = make_contract_image()

    # when
    result = extract_document([image])

    # then
    text = "".join(result.pages[0].text.split())
    assert "임대차계약서" in text
    assert "보증금" in text
