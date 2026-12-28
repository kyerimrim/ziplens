"""INT8 모델 만들기: uv run --with onnx python -m backend.law.evaluation.quantize"""

import shutil

from backend.law import embedding
from backend.law.evaluation.run import INT8_DIRECTORY


def main() -> None:
    # onnx 패키지가 필요해 여기서 import한다.
    from onnxruntime.quantization import QuantType, quantize_dynamic

    source = embedding.WEIGHTS / "onnx"
    INT8_DIRECTORY.mkdir(parents=True, exist_ok=True)
    quantize_dynamic(
        source / "model.onnx",
        INT8_DIRECTORY / "model.onnx",
        weight_type=QuantType.QInt8,
    )
    shutil.copy(source / "tokenizer.json", INT8_DIRECTORY)


if __name__ == "__main__":
    main()
