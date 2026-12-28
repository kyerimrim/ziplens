"""3개 법령을 담는 수집본 파일의 검증, 교체, 읽기."""

import os
import tempfile
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from backend.law import statutes

SNAPSHOT_PATH = Path(__file__).parent / "data" / "statutes.json"


class SnapshotArticle(BaseModel):
    article_number: str
    title: str
    text: str


class SnapshotLaw(BaseModel):
    law_name: str
    effective_date: date
    articles: list[SnapshotArticle]


class Snapshot(BaseModel):
    collected_at: date
    laws: list[SnapshotLaw]


def validate(data: Snapshot) -> None:
    """법령 3종이 온전한지 확인한다. 어긋나면 `ValueError`다."""
    if sorted(law.law_name for law in data.laws) != sorted(statutes.LAWS):
        raise ValueError("법령 3종이 하나씩 있지 않습니다.")
    for law in data.laws:
        numbers = [article.article_number for article in law.articles]
        if not numbers:
            raise ValueError(f"{law.law_name}: 조문이 없습니다.")
        if len(numbers) != len(set(numbers)):
            raise ValueError(f"{law.law_name}: 조문번호가 겹칩니다.")
        if law.effective_date > data.collected_at:
            raise ValueError(f"{law.law_name}: 시행일이 수집일보다 늦습니다.")
        if law.law_name == statutes.CIVIL:
            for number in (statutes.CIVIL_FIRST, statutes.CIVIL_LAST):
                if statutes.article_label(number) not in numbers:
                    raise ValueError(f"{law.law_name}: 제{number}조가 없습니다.")


def read(path: Path = SNAPSHOT_PATH) -> Snapshot:
    data = Snapshot.model_validate_json(path.read_text(encoding="utf-8"))
    validate(data)
    return data


def write(data: Snapshot, path: Path = SNAPSHOT_PATH) -> None:
    """임시 파일에 쓰고 다시 검증한 뒤 한 번에 바꾼다."""
    validate(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    os.close(handle)
    temporary = Path(name)
    try:
        temporary.write_text(
            data.model_dump_json(indent=2), encoding="utf-8", newline="\n"
        )
        read(temporary)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
