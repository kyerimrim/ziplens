import json
import logging
import os
from pathlib import Path

import httpx
import pytest

from backend.law import collector, snapshot
from backend.tests.law import fakes

OC = "secret-oc-value"
TOMORROW = "29991231"


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """인증값을 넣고 기존 수집본 자리를 만든다."""
    monkeypatch.setattr(collector.settings, "LAW_API_OC", collector.SecretStr(OC))
    path = tmp_path / "statutes.json"
    path.write_bytes(b"old snapshot")
    return path


def test_law01_ac1_keeps_current_articles_in_order(target: Path) -> None:
    """장 제목, 삭제·이동 조문은 빼고 항·호·목을 원문 순서대로 잇는다."""
    # given
    nested = fakes.unit(
        3,
        2,
        조문내용="제3조의2(가상 제목)",
        항=[
            {
                "항내용": "① 첫 항",
                "호": {
                    "호내용": "1. 첫 호",
                    "목": [{"목내용": [["가. 첫 목", "  이어진 줄"]]}],
                },
            },
            {"항내용": "② 둘째 항"},
        ],
    )
    responses = fakes.bodies()
    responses[fakes.ACT] = fakes.body(
        fakes.ACT,
        [
            fakes.unit(1, 조문여부="전문", 조문내용="제1장 총칙"),
            fakes.unit(1),
            nested,
            fakes.unit(5, 조문제목="", 조문내용="제5조 삭제 <1989.12.30>"),
            fakes.unit(
                2,
                2,
                조문제목="",
                조문내용="제2조의2",
                조문참고자료="[제9조로 이동 <2013.12.30>]",
            ),
        ],
    )

    # when
    code = collector.main(target, fakes.transport(responses))

    # then
    assert code == 0
    laws = {law.law_name: law for law in snapshot.read(target).laws}
    act = laws[fakes.ACT].articles
    assert [a.article_number for a in act] == ["제1조", "제3조의2"]
    assert act[1].text.split("\n") == [
        "제3조의2(가상 제목)",
        "① 첫 항",
        "1. 첫 호",
        "가. 첫 목",
        "이어진 줄",
        "② 둘째 항",
    ]
    civil = [a.article_number for a in laws[fakes.CIVIL].articles]
    assert civil == ["제618조", "제623조", "제654조"]


def _broken(kind: str) -> object:
    """실패하는 세 번째 법령(민법)의 응답을 만든다."""
    units = fakes.civil_units()
    return {
        "connect": httpx.ConnectError("down"),
        "name": fakes.body("난민법", units),
        "empty": fakes.body(fakes.CIVIL, []),
        "blank": fakes.body(
            fakes.CIVIL, [*units, fakes.unit(630, 조문내용="제630조(가상 제목)")]
        ),
        "duplicate": fakes.body(fakes.CIVIL, [*units, fakes.unit(623)]),
        "no654": fakes.body(fakes.CIVIL, units[:3]),
        "future_law": fakes.body(fakes.CIVIL, units, TOMORROW),
        "future_article": fakes.body(
            fakes.CIVIL, [*units, fakes.unit(630, 조문시행일자=TOMORROW)]
        ),
        "api_error": {"result": "사용자 정보 검증에 실패하였습니다."},
        "missing": fakes.body(fakes.CIVIL, [{"조문여부": "조문"}]),
    }[kind]


@pytest.mark.parametrize(
    "kind",
    [
        "connect",
        "name",
        "empty",
        "blank",
        "duplicate",
        "no654",
        "future_law",
        "future_article",
        "api_error",
        "missing",
    ],
)
def test_law01_ac2_bad_response_keeps_old_snapshot(
    target: Path, capsys: pytest.CaptureFixture, kind: str
) -> None:
    """응답이 어긋나면 법령명을 알리고 기존 수집본을 그대로 둔다."""
    # given
    responses = fakes.bodies() | {fakes.CIVIL: _broken(kind)}

    # when
    code = collector.main(target, fakes.transport(responses))

    # then
    assert code == 1
    assert fakes.CIVIL in capsys.readouterr().out
    assert target.read_bytes() == b"old snapshot"
    assert list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize("kind", ["write", "verify", "replace"])
def test_law01_ac2_file_failure_keeps_old_snapshot(
    target: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """임시 파일 쓰기, 재검증, 교체가 실패해도 기존 수집본이 남는다."""

    # given
    def fail(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk")

    if kind == "write":
        monkeypatch.setattr(snapshot.Path, "write_text", fail)
    elif kind == "verify":
        monkeypatch.setattr(snapshot, "read", fail)
    else:
        monkeypatch.setattr(os, "replace", fail)

    # when
    code = collector.main(target, fakes.transport(fakes.bodies()))

    # then
    assert code == 1
    assert target.read_bytes() == b"old snapshot"
    assert list(target.parent.iterdir()) == [target]


def test_law01_ac2_success_replaces_all_laws(target: Path) -> None:
    """정상이면 3개 법령이 모두 새 자료다."""
    # when
    code = collector.main(target, fakes.transport(fakes.bodies()))

    # then
    data = json.loads(target.read_text(encoding="utf-8"))
    assert code == 0
    assert [law["law_name"] for law in data["laws"]] == [
        fakes.ACT,
        fakes.DECREE,
        fakes.CIVIL,
    ]


def test_law01_ac3_key_never_leaves(
    target: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture,
) -> None:
    """인증값은 출력, 로그, 파일에 남지 않고 HTTPS로만 보낸다."""
    # given
    caplog.set_level(logging.DEBUG)
    requests: list[httpx.Request] = []
    error = httpx.ConnectError(f"failed https://www.law.go.kr/?OC={OC}")
    responses = fakes.bodies() | {fakes.CIVIL: error}

    # when
    collector.main(target, fakes.transport(responses, requests))
    collector.main(target, fakes.transport(fakes.bodies(), requests))

    # then
    output = capsys.readouterr()
    assert OC not in output.out + output.err + caplog.text
    assert OC not in target.read_text(encoding="utf-8")
    assert {r.url.scheme for r in requests} == {"https"}


def test_law01_ac3_missing_key_calls_nothing(
    target: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """인증값이 없으면 API를 부르지 않고 변수 이름을 알린다."""
    # given
    monkeypatch.setattr(collector.settings, "LAW_API_OC", None)
    requests: list[httpx.Request] = []

    # when
    code = collector.main(target, fakes.transport(fakes.bodies(), requests))

    # then
    assert code == 1
    assert requests == []
    assert "LAW_API_OC" in capsys.readouterr().out
