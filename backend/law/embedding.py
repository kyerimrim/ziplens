"""임베딩 모델. 모델 받기: uv run python -m backend.law.embedding"""

from functools import cache
from pathlib import Path
from threading import Lock
from typing import Protocol

import numpy as np

REPOSITORY = "BAAI/bge-m3"
REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
WEIGHTS = Path(__file__).resolve().parents[2] / "models" / "weights" / "bge-m3"
MAX_TOKENS = 8192


class EmbeddingModel(Protocol):
    model_id: str
    dimension: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class BgeM3:
    """bge-m3의 Dense Embedding을 CPU에서 만든다. 처음 쓸 때 한 번만 읽는다."""

    dimension = 1024

    def __init__(
        self, directory: Path = WEIGHTS / "onnx", precision: str = "FP32"
    ) -> None:
        self.directory = directory
        self.model_id = f"{REPOSITORY}@{REVISION}/{precision}"
        self._loaded: tuple | None = None
        self._lock = Lock()

    def _load(self) -> tuple:
        # import가 느려서 서버 시작에 영향을 주지 않도록 여기서 한다.
        import onnxruntime
        from tokenizers import Tokenizer

        for name in ("tokenizer.json", "model.onnx"):
            if not (self.directory / name).is_file():
                raise FileNotFoundError(f"모델 파일이 없습니다: {name}")
        tokenizer = Tokenizer.from_file(str(self.directory / "tokenizer.json"))
        session = onnxruntime.InferenceSession(
            str(self.directory / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        return tokenizer.compile(), session

    def embed(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            # 실패하면 아무것도 남기지 않아 다음 호출에서 다시 읽는다.
            if self._loaded is None:
                self._loaded = self._load()
        tokenizer, session = self._loaded
        vectors = []
        # 글을 하나씩 처리해 패딩이 없고 배치 구성에 결과가 달라지지 않는다.
        for text in texts:
            ids = tokenizer.encode(text).ids
            if len(ids) > MAX_TOKENS:
                raise ValueError(f"글이 {MAX_TOKENS}토큰을 넘습니다.")
            feed = {
                "input_ids": np.array([ids], dtype=np.int64),
                "attention_mask": np.ones((1, len(ids)), dtype=np.int64),
            }
            # sentence_embedding은 CLS 벡터다.
            dense = session.run(["sentence_embedding"], feed)[0][0]
            vectors.append((dense / np.linalg.norm(dense)).tolist())
        return vectors


def embed_checked(model: EmbeddingModel, texts: list[str]) -> list[list[float]]:
    """모델이 돌려준 벡터의 개수, 차원, 값을 확인한다."""
    vectors = model.embed(texts)
    if len(vectors) != len(texts):
        raise ValueError("벡터의 개수가 다릅니다.")
    for vector in vectors:
        if len(vector) != model.dimension:
            raise ValueError("벡터의 차원이 다릅니다.")
        if not np.isfinite(vector).all() or not np.linalg.norm(vector):
            raise ValueError("벡터의 값이 잘못되었습니다.")
    return vectors


@cache
def get_model() -> EmbeddingModel:
    """프로세스에서 함께 쓰는 모델."""
    return BgeM3()


def download() -> None:
    from huggingface_hub import snapshot_download

    snapshot_download(
        REPOSITORY, revision=REVISION, allow_patterns=["onnx/*"], local_dir=WEIGHTS
    )


if __name__ == "__main__":
    download()
