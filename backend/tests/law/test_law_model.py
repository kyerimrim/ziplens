import socket

import numpy as np
import pytest

from backend.law import embedding


@pytest.mark.integration
def test_law01_ac18_real_model_embeds_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """받아 둔 모델이 네트워크 없이 길이 1인 1,024차원 벡터를 만든다."""

    # given
    def refuse(*_args: object) -> None:
        raise AssertionError("network")

    monkeypatch.setattr(socket.socket, "connect", refuse)

    # when
    vectors = embedding.embed_checked(
        embedding.BgeM3(),
        ["집주인이 바뀌면 나가야 하나요?", "보증금을 돌려받지 못했어요."],
    )

    # then
    assert [len(v) for v in vectors] == [1024, 1024]
    assert np.linalg.norm(vectors, axis=1) == pytest.approx([1, 1], abs=0.001)
