import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from backend.law import embedding


class CountingModel(embedding.BgeM3):
    """모델 파일 대신 가짜 토크나이저와 세션을 읽고 읽은 횟수를 센다."""

    def __init__(self, tokens: int = 3, fail_first: bool = False) -> None:
        super().__init__()
        self.loads = 0
        self.tokens = tokens
        self.fail_first = fail_first

    def _load(self) -> tuple:
        time.sleep(0.05)
        self.loads += 1
        if self.fail_first and self.loads == 1:
            raise OSError("broken")
        encoded = SimpleNamespace(ids=list(range(self.tokens)))
        tokenizer = SimpleNamespace(encode=lambda _text: encoded)
        output = np.full((1, 1024), 2.0, dtype=np.float32)
        session = SimpleNamespace(run=lambda _names, _feed: [output])
        return tokenizer, session


def test_law01_ac6_concurrent_first_calls_load_once() -> None:
    """동시에 처음 불러도 한 번만 읽고 벡터를 정규화한다."""
    # given
    model = CountingModel()
    results: list = []
    threads = [
        threading.Thread(target=lambda: results.append(model.embed(["가"])))
        for _ in range(10)
    ]

    # when
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    model.embed(["나"])

    # then
    assert model.loads == 1
    assert len(results) == 10
    assert np.linalg.norm(results[0][0]) == pytest.approx(1)


def test_law01_ac6_failed_load_is_retried() -> None:
    """첫 읽기가 실패하면 다음 호출에서 다시 읽는다."""
    # given
    model = CountingModel(fail_first=True)

    # when
    with pytest.raises(OSError, match="broken"):
        model.embed(["가"])
    vectors = model.embed(["가"])

    # then
    assert model.loads == 2
    assert len(vectors[0]) == 1024


def test_law01_ac7_missing_files_fail_without_download(tmp_path: Path) -> None:
    """모델 파일이 없으면 내려받지 않고 실패한다."""
    # given
    model = embedding.BgeM3(tmp_path)

    # when / then
    with pytest.raises(FileNotFoundError):
        model.embed(["가"])
    assert list(tmp_path.iterdir()) == []


def test_law01_ac16_too_long_text_is_not_truncated() -> None:
    """8,192토큰을 넘으면 자르지 않고 실패한다."""
    # when / then
    assert CountingModel(tokens=8192).embed(["가"])
    with pytest.raises(ValueError, match="8192"):
        CountingModel(tokens=8193).embed(["가"])


@pytest.mark.parametrize(
    "vectors",
    [[[1.0, 0.0]], [[1.0, float("nan"), 0.0]], [[0.0, 0.0, 0.0]], []],
)
def test_law01_ac23_bad_vectors_are_rejected(vectors: list) -> None:
    """차원, NaN, 영벡터, 개수가 어긋나면 실패한다."""
    # given
    model = SimpleNamespace(dimension=3, embed=lambda _texts: vectors)

    # when / then
    with pytest.raises(ValueError, match="벡터"):
        embedding.embed_checked(model, ["가"])
