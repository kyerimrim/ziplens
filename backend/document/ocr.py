from functools import cache
from typing import TYPE_CHECKING

import numpy as np
from PIL import Image

if TYPE_CHECKING:
    from paddleocr import PaddleOCR


def recognize_text(image: Image.Image) -> str:
    """RGB 이미지에서 글자를 읽어 줄바꿈으로 이어 붙인다."""
    # PaddleOCR은 BGR 순서의 배열을 받는다.
    bgr_image = np.asarray(image)[:, :, ::-1]
    results = _get_engine().predict(bgr_image)
    return "\n".join(text for result in results for text in result["rec_texts"])


@cache
def _get_engine() -> "PaddleOCR":
    """OCR 모델을 처음 쓸 때 한 번만 불러온다."""
    # import가 느려서 서버 시작과 기본 테스트에 영향을 주지 않도록 여기서 한다.
    from paddleocr import PaddleOCR

    return PaddleOCR(
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="korean_PP-OCRv5_mobile_rec",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        engine="onnxruntime",
        device="cpu",
    )
