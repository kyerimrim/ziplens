import re
from pathlib import Path

import pytest

from backend.core.config import Settings

RECORD = Path(__file__).resolve().parents[3] / "docs" / "eval" / "LAW-01.md"


@pytest.mark.parametrize(
    "item", ["Open API", "출처 URL", "ONNX CPU 추론", "PaddleOCR 동시 실행"]
)
def test_law01_ac26_precheck_is_recorded(item: str) -> None:
    """사전 검증 항목마다 날짜, 환경, 측정값, 통과 여부가 있는지 확인한다."""
    # given
    text = RECORD.read_text(encoding="utf-8")

    # when
    section = re.search(
        rf"^### {item}\n(.*?)(?=^##|\Z)", text, re.MULTILINE | re.DOTALL
    )

    # then
    assert section is not None
    for label in ["실행일", "환경", "측정값", "통과 여부"]:
        assert re.search(rf"^- {label}: \S", section[1], re.MULTILINE), label


def test_law01_ac20_recorded_threshold_is_the_default() -> None:
    """기록한 임계값이 설정의 기본값과 같은지 확인한다."""
    # given
    text = RECORD.read_text(encoding="utf-8")

    # when
    recorded = re.search(r"^- 임계값: (-?\d\.\d{4})\b", text, re.MULTILINE)

    # then
    assert recorded is not None
    assert float(recorded[1]) == Settings.model_fields["LAW_MIN_SIMILARITY"].default
