"""국가법령정보 Open API로 수집본을 만든다: uv run python -m backend.law.collector"""

import logging
import re
import sys
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
from pydantic import SecretStr

from backend.core.config import settings
from backend.law import snapshot, statutes

BASE_URL = "https://www.law.go.kr/DRF/"
KST = timezone(timedelta(hours=9))
_MOVED = re.compile(r"\[제\d+조(의\d+)?로 이동")


def _as_list(value: object) -> list:
    """API는 항목이 하나면 객체, 여럿이면 목록으로 준다."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _strings(value: object) -> Iterator[str]:
    """`목내용`처럼 중첩 목록일 수 있는 글을 순서대로 꺼낸다."""
    for item in _as_list(value):
        if isinstance(item, list):
            yield from _strings(item)
        else:
            yield item.strip()


def _lines(unit: dict) -> Iterator[str]:
    """조문, 항, 호, 목의 글을 원문 순서대로 꺼낸다."""
    yield from _strings(unit["조문내용"])
    for paragraph in _as_list(unit.get("항")):
        yield from _strings(paragraph.get("항내용"))
        for item in _as_list(paragraph.get("호")):
            yield from _strings(item.get("호내용"))
            for sub in _as_list(item.get("목")):
                yield from _strings(sub.get("목내용"))


def _date(value: str) -> date:
    return datetime.strptime(value, "%Y%m%d").date()


def parse_law(body: dict, law_name: str, today: date) -> snapshot.SnapshotLaw:
    """본문 조회 응답에서 현행 조문만 꺼낸다."""
    law = body["법령"]
    if law["기본정보"]["법령명_한글"] != law_name:
        raise ValueError("법령명이 다릅니다.")
    articles = []
    for unit in _as_list(law["조문"]["조문단위"]):
        if unit["조문여부"] != "조문":
            continue
        number = int(unit["조문번호"])
        in_range = statutes.CIVIL_FIRST <= number <= statutes.CIVIL_LAST
        if law_name == statutes.CIVIL and not in_range:
            continue
        label = statutes.article_label(number, int(unit.get("조문가지번호") or 0))
        title = unit.get("조문제목", "").strip()
        text = "\n".join(line for line in _lines(unit) if line)
        if re.match(rf"{label}\s*삭제", text):
            continue
        heading = f"{label}({title})" if title else label
        if not text.removeprefix(heading).strip():
            if _MOVED.match(unit.get("조문참고자료", "").strip()):
                continue
            raise ValueError(f"{label}: 내용이 없습니다.")
        if _date(unit["조문시행일자"]) > today:
            raise ValueError(f"{label}: 시행일이 수집일보다 늦습니다.")
        articles.append(
            snapshot.SnapshotArticle(article_number=label, title=title, text=text)
        )
    return snapshot.SnapshotLaw(
        law_name=law_name,
        effective_date=_date(law["기본정보"]["시행일자"]),
        articles=articles,
    )


def _get(client: httpx.Client, path: str, params: dict) -> dict:
    response = client.get(path, params=params)
    if response.status_code != 200:
        raise ValueError(f"HTTP {response.status_code}")
    return response.json()


def _fetch(client: httpx.Client, oc: str, law_name: str) -> dict:
    """법령명으로 현행 법령을 찾아 본문을 받는다."""
    params = {"OC": oc, "type": "JSON", "target": "eflaw"}
    found = _get(client, "lawSearch.do", params | {"query": law_name, "nw": 3})
    rows = _as_list(found["LawSearch"]["law"])
    row = next((r for r in rows if r["법령명한글"] == law_name), None)
    if row is None:
        raise ValueError("현행 법령을 찾지 못했습니다.")
    params |= {"MST": row["법령일련번호"], "efYd": row["시행일자"]}
    return _get(client, "lawService.do", params)


def main(
    path: Path = snapshot.SNAPSHOT_PATH, transport: httpx.BaseTransport | None = None
) -> int:
    key: SecretStr | None = settings.LAW_API_OC
    if key is None or not key.get_secret_value():
        print("LAW_API_OC가 없습니다.")
        return 1
    # httpx는 인증값이 든 요청 URL을 로그에 남긴다.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)

    today = datetime.now(KST).date()
    law_name = ""
    try:
        laws = []
        with httpx.Client(base_url=BASE_URL, timeout=60, transport=transport) as client:
            for law_name in statutes.LAWS:
                body = _fetch(client, key.get_secret_value(), law_name)
                laws.append(parse_law(body, law_name, today))
        law_name = "수집본"
        snapshot.write(snapshot.Snapshot(collected_at=today, laws=laws), path)
    except Exception as error:  # noqa: BLE001
        # 예외 메시지에 요청 URL이 들어갈 수 있어 직접 만든 사유만 출력한다.
        own = type(error) is ValueError
        reason = str(error) if own else type(error).__name__
        print(f"수집 실패 - {law_name}: {reason}")
        return 1
    for law in laws:
        print(
            f"{law.law_name}: 조문 {len(law.articles)}개, 시행일 {law.effective_date}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
