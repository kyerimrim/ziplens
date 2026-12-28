"""ANL-02 개인정보, 메모리, 네트워크, 비정상 입력, 성능."""

import builtins
import gc
import logging
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.analysis.schemas import OwnerIdentifier, RegistryExtraction
from backend.tests.analysis.helpers import all_strings
from backend.tests.analysis.registry_samples import (
    EULGU,
    KIM_HOME,
    extract,
    summary_of,
)

_PII = (
    "900101-1234567",
    "1985년 3월 3일",
    "010-1234-5678",
    "kim@example.com",
    "110-123-456789",
)
_FRONT, _BACK = "900101", "1234567"


def secrets() -> RegistryExtraction:
    """개인정보를 주소, 소유자, 권리, 요약의 줄에 섞은 등기부를 구조화한다."""
    resident, birth, phone, mail, account = _PII
    gapgu = [
        f"1 소유권보존 2015년3월2일 소유자 김철수 {resident}",
        f"{KIM_HOME} {phone}",
        f"{mail} 생년월일 {birth}",
        f"2 가압류 2021년5월1일 계좌번호 {account} {phone}",
    ]
    eulgu = [f"{EULGU[0]} {mail}", f"근저당권자 {phone} 계좌 {account}"]
    summary = summary_of([f"2 가압류 {phone} {mail}"], [f"1 근저당권설정 {resident}"])
    return extract(gapgu=gapgu, eulgu=eulgu, summary=summary)


def test_anl02_ac20_no_pii_in_any_string() -> None:
    """화면용 문자열에 개인정보가 없고 이름과 주소는 남는다."""
    # when
    result = secrets()

    # then
    text = "\n".join(all_strings(result.fields))
    assert not any(value in text for value in (*_PII, _FRONT, _BACK))
    owner = result.fields.owners.value[0]
    assert owner.name.value == "김철수"
    assert owner.address.value.startswith(KIM_HOME)
    assert "[" not in owner.name.value + owner.address.value
    assert result.owner_identifiers[0].resident_number_front == _FRONT


def test_anl02_ac20_nothing_is_logged_or_saved(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """번호를 출력, 로그, 파일에 남기지 않는다."""

    # given
    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("파일을 만들면 안 된다")

    monkeypatch.setattr(builtins, "open", fail)
    monkeypatch.setattr(Path, "open", fail)
    monkeypatch.setattr(tempfile, "mkstemp", fail)
    caplog.set_level(logging.DEBUG)

    # when
    result = secrets()
    dumps = [repr(result), str(result.model_dump()), result.model_dump_json()]
    with pytest.raises(ValidationError) as error:
        OwnerIdentifier(owner_id=1, resident_number_front=f"{_FRONT}-{_BACK}")
    dumps += [str(error.value), caplog.text, *capsys.readouterr()]

    # then
    for text in dumps:
        assert _FRONT not in text and _BACK not in text


def test_anl02_ac21_identifier_is_not_retained() -> None:
    """결과를 버리면 식별 정보가 남지 않는다."""
    # given
    result = secrets()

    # when
    del result
    gc.collect()

    # then
    assert not [o for o in gc.get_objects() if isinstance(o, OwnerIdentifier)]


def test_anl02_ac22_works_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """네트워크 없이 동작한다."""

    # given
    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("네트워크를 쓰면 안 된다")

    monkeypatch.setattr(socket.socket, "connect", fail)

    # when
    result = extract()

    # then
    assert result.fields.owners.value


_SCRIPT = """
import sys
from backend.analysis.registry import structure_registry
from backend.document.schemas import ExtractedDocument, PageText

unit = sys.argv[1].encode().decode("unicode_escape")
body = (unit * 20000)[:20000]
text = "【 갑 구 】\\n1 소유권보존 소유자 김철수\\n" + body + "\\n【 을 구 】\\n" + body
page = PageText(page_number=1, text=text, method="text", readable=True)
structure_registry(ExtractedDocument(pages=[page]))
"""


@pytest.mark.parametrize(
    "unit",
    [
        "3 근저당권설정 ",
        "3번",
        "말소",
        "공유자 ",
        "【 갑 구 】",
        "9",
        " ",
        "\n",
    ],
)
def test_anl02_ac24_long_repeated_text_finishes(unit: str) -> None:
    """긴 반복 입력도 10초 안에 반환한다."""
    # when
    escaped = unit.encode("unicode_escape").decode()

    # then
    subprocess.run([sys.executable, "-c", _SCRIPT, escaped], check=True, timeout=10)


def test_anl02_ac24_oversized_values_are_rejected() -> None:
    """51자 이름과 201자 주소는 형식 오류다."""
    # given
    name, home = "가" * 51, "서울특별시 " + "가" * 196

    # when
    owner = extract(
        gapgu=["1 소유권보존 2015년3월2일 소유자", f"{name} 900101-*******", home]
    ).fields.owners.value[0]

    # then
    for field in (owner.name, owner.address):
        assert (field.value, field.confidence) == (None, "low")
        assert len(field.source_text) <= 200


_PERF = """
from backend.analysis.registry import structure_registry
from backend.document.schemas import ExtractedDocument, PageText
from backend.tests.analysis.registry_samples import GAPGU, registry_lines, summary_of

def mortgage(n):
    return f"{n} 근저당권설정 2020년1월1일 설정계약 채권최고액 금10,000,000원"

pages = ["\\n".join(registry_lines(gapgu=GAPGU, eulgu=[mortgage(1)])[:-1])]
rank = 2
for _ in range(18):
    lines = []
    while len("\\n".join(lines)) < 2000:
        lines += [mortgage(rank), "채무자 김철수 근저당권자 주식회사가상은행"]
        lines += [f"{rank + 1} {rank}번근저당권설정등기말소 2021년1월1일 해지"]
        rank += 2
    pages.append("\\n".join(lines))
rows = summary_of(["2 가압류"], [mortgage(1), mortgage(rank)])
last = [mortgage(rank), "주요 등기사항 요약 (참고용)", *rows]
pages.append("\\n".join(last + ["안내 문장입니다."] * 150))
document = ExtractedDocument(
    pages=[
        PageText(page_number=n, text=t, method="text", readable=True)
        for n, t in enumerate(pages, 1)
    ]
)
ranks = [m.rank_number for m in structure_registry(document).fields.mortgages.value]
assert ranks[0] == "1" and ranks[-1] == str(rank)
"""


def test_anl02_ac26_twenty_pages_within_ten_seconds() -> None:
    """20페이지 등기부를 10초 안에 처음부터 끝까지 읽는다."""
    subprocess.run([sys.executable, "-c", _PERF], check=True, timeout=10)


def test_anl02_ac20_joined_address_is_masked_again() -> None:
    """줄이 나뉘어 놓친 번호는 이어 붙인 뒤에 가린다."""
    # when
    fields = extract(
        gapgu=[
            "1 소유권보존 2015년3월2일 소유자 김철수",
            f"{KIM_HOME} 010-1234-",
            "5678",
        ]
    ).fields

    # then
    assert "5678" not in fields.owners.value[0].address.value
