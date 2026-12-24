import tempfile
from io import BytesIO, StringIO
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from backend.core.exceptions import (
    BadRequestException,
    FileTooLargeException,
    ServiceUnavailableException,
    UnreadableDocumentException,
    UnsupportedFileException,
)
from backend.document.service import extract_document

MAX_FILE_BYTES = 10 * 1024 * 1024
EMPTY_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>"
)


class FakeOcr:
    """정해 둔 결과를 차례로 돌려주고, 전달받은 이미지 크기를 기록하는 가짜 OCR."""

    def __init__(self, *results: str | Exception) -> None:
        self.results = list(results)
        self.sizes: list[tuple[int, int]] = []

    def __call__(self, image: Image.Image) -> str:
        self.sizes.append(image.size)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def make_pdf(*page_texts: str, width: float = 595, height: float = 842) -> bytes:
    """페이지마다 주어진 텍스트를 넣은 PDF를 만든다. 빈 문자열이면 빈 페이지다."""
    with pymupdf.open() as document:
        for text in page_texts:
            page = document.new_page(width=width, height=height)
            if text:
                page.insert_text((50, 50), text)
        return document.tobytes()


def make_image(
    image_format: str,
    size: tuple[int, int] = (200, 100),
    mode: str = "RGB",
    orientation: int | None = None,
) -> bytes:
    """주어진 형식과 크기의 단색 이미지를 만든다. orientation은 EXIF 회전값이다."""
    image = Image.new(mode, size)
    exif = Image.Exif()
    if orientation is not None:
        exif[0x0112] = orientation
    buffer = BytesIO()
    image.save(buffer, image_format, exif=exif)
    return buffer.getvalue()


def test_doc01_ac1_text_pdf_skips_ocr() -> None:
    """글자가 충분한 텍스트 PDF는 OCR 없이 추출한다."""
    # given
    ocr = FakeOcr()
    pdf = make_pdf("A" * 30, "B" * 40)

    # when
    result = extract_document([pdf], ocr)

    # then
    assert [page.text.strip() for page in result.pages] == ["A" * 30, "B" * 40]
    assert [page.page_number for page in result.pages] == [1, 2]
    assert all(page.method == "text" and page.readable for page in result.pages)
    assert ocr.sizes == []


def test_doc01_ac2_only_page_under_30_chars_uses_ocr() -> None:
    """텍스트 레이어가 30자 미만인 페이지만 OCR한다."""
    # given
    ocr = FakeOcr("ocr text")
    pdf = make_pdf("A" * 30, "B" * 29)

    # when
    result = extract_document([pdf], ocr)

    # then
    assert [page.method for page in result.pages] == ["text", "ocr"]
    assert result.pages[1].text == "ocr text"
    assert len(ocr.sizes) == 1


def test_doc01_ac3_mixed_files_keep_page_order() -> None:
    """PDF와 이미지를 섞어도 올린 순서대로 페이지 번호가 이어진다."""
    # given
    ocr = FakeOcr("jpeg text", "png text")
    files = [make_pdf("A" * 30, "B" * 30), make_image("JPEG"), make_image("PNG")]

    # when
    result = extract_document(files, ocr)

    # then
    assert [page.page_number for page in result.pages] == [1, 2, 3, 4]
    assert [page.text.strip() for page in result.pages] == [
        "A" * 30,
        "B" * 30,
        "jpeg text",
        "png text",
    ]
    assert [page.method for page in result.pages] == ["text", "text", "ocr", "ocr"]


def test_doc01_ac5_exif_rotation_is_applied() -> None:
    """EXIF 회전값이 있는 사진은 바로 세운 뒤 OCR한다."""
    # given
    ocr = FakeOcr("text")
    photo = make_image("JPEG", size=(200, 100), orientation=6)

    # when
    extract_document([photo], ocr)

    # then
    assert ocr.sizes == [(100, 200)]


def test_doc01_ac6_large_image_is_resized() -> None:
    """긴 변이 4000px을 넘는 이미지는 비율을 유지해 줄인다."""
    # given
    ocr = FakeOcr("text")

    # when
    extract_document([make_image("PNG", size=(5000, 2500))], ocr)

    # then
    assert ocr.sizes == [(4000, 2000)]


def test_doc01_ac7_large_pdf_page_is_limited() -> None:
    """큰 PDF 페이지도 긴 변이 4000px을 넘지 않는 이미지로 바꾼다."""
    # given
    ocr = FakeOcr("text")
    pdf = make_pdf("", width=1001, height=2003)

    # when
    extract_document([pdf], ocr)

    # then
    assert max(ocr.sizes[0]) <= 4000


@pytest.mark.parametrize("content", [b"plain text", b""])
def test_doc01_ac4_unsupported_file_is_rejected(content: bytes) -> None:
    """지원하지 않는 형식과 빈 파일은 몇 번째 파일인지 알려주며 거부한다."""
    # given
    ocr = FakeOcr()

    # when
    with pytest.raises(UnsupportedFileException) as exc_info:
        extract_document([make_image("PNG"), content], ocr)

    # then
    assert "2번째" in exc_info.value.message
    assert ocr.sizes == []


def test_doc01_ac11_empty_list_is_rejected() -> None:
    """파일이 없으면 거부한다."""
    # when
    with pytest.raises(BadRequestException) as exc_info:
        extract_document([], FakeOcr())

    # then
    assert exc_info.value.message == "파일을 1개 이상 올려 주세요."


@pytest.mark.parametrize(
    "broken_file",
    [
        b"%PDF-1.7\nbroken",
        EMPTY_PDF,
        make_image("JPEG")[:300],
        make_image("PNG", size=(10_001, 10_000), mode="1"),
    ],
    ids=["broken_pdf", "no_page_pdf", "truncated_jpeg", "over_100m_pixels"],
)
def test_doc01_ac12_broken_file_is_rejected_before_ocr(broken_file: bytes) -> None:
    """열 수 없는 파일이 하나라도 있으면 OCR 전에 거부한다."""
    # given
    ocr = FakeOcr()

    # when
    with pytest.raises(UnreadableDocumentException) as exc_info:
        extract_document([make_image("PNG"), broken_file], ocr)

    # then
    assert (
        exc_info.value.message == "2번째 파일을 열 수 없습니다. 파일을 확인해 주세요."
    )
    assert ocr.sizes == []


def test_doc01_ac13_encrypted_pdf_is_rejected() -> None:
    """열 때 암호가 필요한 PDF는 거부한다."""
    # given
    with pymupdf.open() as document:
        document.new_page()
        pdf = document.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="user", owner_pw="owner"
        )

    # when
    with pytest.raises(UnreadableDocumentException) as exc_info:
        extract_document([pdf], FakeOcr())

    # then
    assert "1번째 파일에 암호가 걸려 있습니다." in exc_info.value.message


def test_doc01_ac14_size_and_page_limits() -> None:
    """10MB와 20페이지까지는 받고, 넘으면 거부한다."""
    # given
    max_size_file = make_image("JPEG").ljust(MAX_FILE_BYTES, b"\0")
    max_page_files = [make_pdf(*["A" * 30] * 19), make_image("PNG")]

    # when
    size_result = extract_document([max_size_file], FakeOcr("text"))
    page_result = extract_document(max_page_files, FakeOcr("text"))
    with pytest.raises(FileTooLargeException) as size_error:
        extract_document([max_size_file + b"\0"], FakeOcr())
    with pytest.raises(FileTooLargeException) as page_error:
        extract_document([*max_page_files, make_image("PNG")], FakeOcr())

    # then
    assert len(size_result.pages) == 1
    assert len(page_result.pages) == 20
    assert size_error.value.message == "1번째 파일이 10MB를 넘습니다."
    assert page_error.value.message == "문서는 20페이지까지 올릴 수 있습니다."


def test_doc01_ac8_short_text_layer_is_fallback() -> None:
    """OCR 결과가 비면 짧은 텍스트 레이어라도 대신 쓴다."""
    # given
    ocr = FakeOcr(" \n")

    # when
    result = extract_document([make_pdf("A" * 10)], ocr)

    # then
    page = result.pages[0]
    assert page.text.strip() == "A" * 10
    assert (page.method, page.readable) == ("text", True)
    assert len(ocr.sizes) == 1


def test_doc01_ac9_blank_page_is_marked_unreadable() -> None:
    """글자를 얻지 못한 페이지만 표시하고 나머지는 계속 처리한다."""
    # given
    ocr = FakeOcr("first", " \n", "third")

    # when
    result = extract_document([make_image("PNG")] * 3, ocr)

    # then
    assert [page.text for page in result.pages] == ["first", "", "third"]
    assert [page.method for page in result.pages] == ["ocr", "ocr", "ocr"]
    assert [page.readable for page in result.pages] == [True, False, True]


def test_doc01_ac10_ocr_error_page_is_marked_unreadable(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """OCR 엔진 오류가 난 페이지만 표시하고 나머지는 계속 처리한다."""
    # given
    ocr = FakeOcr(RuntimeError("engine error"), "second")

    # when
    result = extract_document([make_image("PNG")] * 2, ocr)

    # then
    assert [page.readable for page in result.pages] == [False, True]
    assert [page.text for page in result.pages] == ["", "second"]
    assert "page=1" in caplog.text


def test_doc01_ac15_all_blank_pages_raise_unreadable() -> None:
    """모든 페이지에서 글자를 얻지 못하면 읽을 수 없는 문서로 거부한다."""
    # given
    files = [make_pdf(""), make_image("PNG")]

    # when
    with pytest.raises(UnreadableDocumentException) as exc_info:
        extract_document(files, FakeOcr("", ""))

    # then
    assert (
        exc_info.value.message
        == "문서에서 글자를 읽지 못했습니다. 더 선명한 파일을 올려 주세요."
    )


@pytest.mark.parametrize("second_result", [RuntimeError("engine error"), ""])
def test_doc01_ac16_all_ocr_errors_raise_unavailable(
    second_result: str | Exception,
) -> None:
    """모든 페이지를 못 읽었고 OCR 엔진 오류가 있으면 일시적 장애로 알린다."""
    # given
    ocr = FakeOcr(RuntimeError("engine error"), second_result)

    # when
    with pytest.raises(ServiceUnavailableException) as exc_info:
        extract_document([make_image("PNG")] * 2, ocr)

    # then
    assert exc_info.value.message == "문서 인식 기능을 일시적으로 이용할 수 없습니다."


def test_doc01_ac17_content_is_not_logged_or_saved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """문서 내용이 로그, 콘솔, 예외 메시지, 디스크에 남지 않는다."""
    # given
    secret = "SecretValue"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    caplog.set_level("DEBUG")
    # PyMuPDF는 import할 때의 출력 대상을 계속 쓰므로 capfd로는 잡히지 않는다.
    mupdf_output = StringIO()
    monkeypatch.setattr(pymupdf, "_g_out_message", mupdf_output)
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((50, 50), "text")
        # 잘못된 명령어를 넣어 MuPDF가 문서 내용이 담긴 경고를 내게 한다.
        document.update_stream(page.get_contents()[0], secret.encode())
        broken_pdf = document.tobytes()
    ocr = FakeOcr(RuntimeError(secret), RuntimeError(secret))

    # when
    with pytest.raises(ServiceUnavailableException) as exc_info:
        extract_document([broken_pdf, make_image("PNG")], ocr)

    # then
    captured = capfd.readouterr()
    assert secret not in caplog.text
    assert secret not in captured.out + captured.err
    assert secret not in mupdf_output.getvalue()
    assert secret not in str(exc_info.value)
    assert exc_info.value.__context__ is None
    assert list(tmp_path.iterdir()) == []
