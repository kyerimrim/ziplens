import logging
from collections.abc import Callable
from io import BytesIO
from threading import Lock

import pymupdf
from PIL import Image, ImageOps

from backend.core.exceptions import (
    BadRequestException,
    FileTooLargeException,
    ServiceUnavailableException,
    UnreadableDocumentException,
    UnsupportedFileException,
)
from backend.document.ocr import recognize_text
from backend.document.schemas import ExtractedDocument, PageText

logger = logging.getLogger(__name__)

# MuPDF 메시지에는 문서 내용이 섞일 수 있어 콘솔에 출력하지 않는다.
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PAGES = 20
MAX_IMAGE_PIXELS = 100_000_000
IMAGE_SIGNATURES = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")
MIN_TEXT_LAYER_CHARS = 30
PDF_RENDER_DPI = 200
MAX_IMAGE_SIDE = 4000

# PyMuPDF는 멀티스레드를 지원하지 않아 한 번에 문서 하나만 처리한다.
_extract_lock = Lock()


def extract_document(
    files: list[bytes], ocr: Callable[[Image.Image], str] = recognize_text
) -> ExtractedDocument:
    """파일들을 검사한 뒤 순서대로 읽어 페이지별 텍스트를 추출한다."""
    with _extract_lock:
        _validate_files(files)
        return _extract_pages(files, ocr)


def _extract_pages(
    files: list[bytes], ocr: Callable[[Image.Image], str]
) -> ExtractedDocument:
    """검사를 마친 파일들을 페이지 순서대로 읽는다."""
    pages: list[PageText] = []
    ocr_failed = False

    def run_ocr(image: Image.Image) -> str:
        """OCR 엔진 오류가 나면 글자를 얻지 못한 것으로 본다."""
        nonlocal ocr_failed
        try:
            return ocr(image)
        except Exception:  # noqa: BLE001
            ocr_failed = True
            # 예외 메시지에 문서 내용이 담길 수 있어 페이지 번호만 남긴다.
            logger.warning("OCR에 실패했습니다. page=%d", len(pages) + 1)
            return ""

    for file in files:
        if _is_pdf(file):
            with pymupdf.open(stream=file, filetype="pdf") as pdf:
                for page in pdf:
                    pages.append(_read_pdf_page(page, len(pages) + 1, run_ocr))
        else:
            text = run_ocr(_open_image(file))
            pages.append(_ocr_page(text, len(pages) + 1))

    if not any(page.readable for page in pages):
        if ocr_failed:
            raise ServiceUnavailableException(
                "문서 인식 기능을 일시적으로 이용할 수 없습니다."
            )
        raise UnreadableDocumentException(
            "문서에서 글자를 읽지 못했습니다. 더 선명한 파일을 올려 주세요."
        )
    return ExtractedDocument(pages=pages)


def _validate_files(files: list[bytes]) -> None:
    """OCR을 시작하기 전에 모든 파일을 검사한다."""
    if not files:
        raise BadRequestException("파일을 1개 이상 올려 주세요.")
    page_count = 0
    for order, file in enumerate(files, start=1):
        if len(file) > MAX_FILE_BYTES:
            raise FileTooLargeException(f"{order}번째 파일이 10MB를 넘습니다.")
        if not (_is_pdf(file) or file.startswith(IMAGE_SIGNATURES)):
            raise UnsupportedFileException(
                f"{order}번째 파일은 지원하지 않는 형식입니다. "
                "PDF, JPG, PNG만 올릴 수 있습니다."
            )
        page_count += _count_pages(file, order)
    if page_count > MAX_PAGES:
        raise FileTooLargeException("문서는 20페이지까지 올릴 수 있습니다.")


def _count_pages(file: bytes, order: int) -> int:
    """파일을 끝까지 열어 보고 페이지 수를 센다. 열 수 없으면 거부한다."""
    page_count = 0
    needs_password = False
    try:
        if _is_pdf(file):
            with pymupdf.open(stream=file, filetype="pdf") as pdf:
                needs_password = bool(pdf.needs_pass)
                if not needs_password:
                    page_count = sum(1 for _ in pdf)
        else:
            _open_image(file)
            page_count = 1
    except Exception:  # noqa: BLE001
        # 손상된 파일은 라이브러리마다 다른 예외를 내므로 모두 열 수 없음으로 본다.
        page_count = 0
    if needs_password:
        raise UnreadableDocumentException(
            f"{order}번째 파일에 암호가 걸려 있습니다. "
            "암호를 해제한 뒤 다시 올려 주세요."
        )
    if page_count == 0:
        raise UnreadableDocumentException(
            f"{order}번째 파일을 열 수 없습니다. 파일을 확인해 주세요."
        )
    return page_count


def _is_pdf(file: bytes) -> bool:
    return file.startswith(b"%PDF-")


def _read_pdf_page(
    page: pymupdf.Page, page_number: int, ocr: Callable[[Image.Image], str]
) -> PageText:
    """텍스트 레이어가 충분하면 그대로 쓰고, 부족하면 이미지로 바꿔 OCR한다."""
    text = page.get_text()
    if _count_chars(text) >= MIN_TEXT_LAYER_CHARS:
        return PageText(
            page_number=page_number, text=text, method="text", readable=True
        )
    ocr_text = ocr(_render_page(page))
    if _count_chars(ocr_text) == 0 and _count_chars(text) > 0:
        return PageText(
            page_number=page_number, text=text, method="text", readable=True
        )
    return _ocr_page(ocr_text, page_number)


def _ocr_page(text: str, page_number: int) -> PageText:
    """OCR 결과를 페이지로 만든다. 글자가 없으면 읽지 못한 페이지로 표시한다."""
    readable = _count_chars(text) > 0
    return PageText(
        page_number=page_number,
        text=text if readable else "",
        method="ocr",
        readable=readable,
    )


def _count_chars(text: str) -> int:
    """공백을 뺀 글자 수를 센다."""
    return len("".join(text.split()))


def _open_image(file: bytes) -> Image.Image:
    """이미지를 열어 EXIF 회전을 적용하고 최대 크기로 줄인다."""
    image = Image.open(BytesIO(file))
    if image.width * image.height > MAX_IMAGE_PIXELS:
        raise ValueError("이미지 화소 수가 한도를 넘습니다.")
    image = ImageOps.exif_transpose(image)
    return _limit_size(image.convert("RGB"))


def _render_page(page: pymupdf.Page) -> Image.Image:
    """PDF 페이지를 이미지로 바꾼다. 큰 페이지는 배율부터 낮춘다."""
    longest_side = max(page.rect.width, page.rect.height)
    zoom = min(PDF_RENDER_DPI / 72, MAX_IMAGE_SIDE / longest_side)
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    # 배율을 낮춰도 반올림 때문에 1px 넘을 수 있어 한 번 더 제한한다.
    return _limit_size(pixmap.pil_image())


def _limit_size(image: Image.Image) -> Image.Image:
    """긴 변이 최대 크기를 넘으면 비율을 유지해 줄인다."""
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
    return image
