import json
from pathlib import Path

import pytest
import token_usage


def write_transcript(path: Path, *ids: str, output: int = 10) -> None:
    """응답마다 같은 줄이 두 번 기록된 가상 대화 기록을 만든다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"type": "user", "message": {"content": "비밀 질문"}})]
    for message_id in ids:
        entry = {
            "type": "assistant",
            "timestamp": "2026-12-24T03:00:00.000Z",
            "sessionId": "s1",
            "message": {
                "id": message_id,
                "model": "claude-test",
                "content": "비밀 답변",
                "usage": {
                    "input_tokens": 1,
                    "output_tokens": output,
                    "cache_creation_input_tokens": 100,
                    "cache_read_input_tokens": 1000,
                },
            },
        }
        lines += [json.dumps(entry, ensure_ascii=False)] * 2
    path.write_text("\n".join(lines) + '\n{"type": "assi', encoding="utf-8")


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """대화 기록 폴더와 누적 폴더를 임시 경로로 바꾼다."""
    transcripts, usage = tmp_path / "transcripts", tmp_path / "usage"
    monkeypatch.setattr(token_usage, "TRANSCRIPTS", transcripts)
    monkeypatch.setattr(token_usage, "USAGE_DIR", usage)
    monkeypatch.setattr(token_usage, "project_name", lambda: "demo")
    return transcripts, usage


def test_report_counts_duplicate_lines_once(env):
    """같은 응답이 여러 줄이어도 한 번만 집계한다."""
    # given
    write_transcript(env[0] / "s1.jsonl", "a", "b")
    # when
    report = token_usage.report()
    # then
    assert "| 전체 | 2 | 20 | 200 | 2,000 | 2,222 |" in report


def test_report_twice_keeps_store_unchanged(env):
    """두 번 실행해도 누적 파일이 달라지지 않는다."""
    # given
    write_transcript(env[0] / "s1.jsonl", "a")
    token_usage.report()
    before = token_usage.store_path().read_text(encoding="utf-8")
    # when
    token_usage.report()
    # then
    assert token_usage.store_path().read_text(encoding="utf-8") == before


def test_session_end_includes_subagents(env):
    """세션 사용량에 서브에이전트 토큰을 포함한다."""
    # given
    main = env[0] / "s1.jsonl"
    write_transcript(main, "a")
    write_transcript(env[0] / "s1" / "subagents" / "agent-1.jsonl", "b")
    # when
    token_usage.session_end({"transcript_path": str(main), "reason": "clear"})
    # then
    assert "합계 2,222" in token_usage.session_start()


def test_report_keeps_usage_after_transcript_deleted(env):
    """대화 기록이 삭제돼도 누적값이 남는다."""
    # given
    main = env[0] / "s1.jsonl"
    write_transcript(main, "a")
    before = token_usage.report()
    main.unlink()
    # when
    after = token_usage.report()
    # then
    assert after == before


def test_report_merges_files_from_other_pcs(env):
    """다른 PC 파일을 합산하고 겹치는 응답은 한 번만 센다."""
    # given
    write_transcript(env[0] / "s1.jsonl", "a", "b")
    token_usage.report()
    token_usage.store_path().rename(env[1] / "demo" / "other-pc.jsonl")
    write_transcript(env[0] / "s1.jsonl", "b", "c")
    # when
    report = token_usage.report()
    # then
    assert "| 전체 | 3 | 30 |" in report


def test_session_message_shown_once_and_only_after_clear(env):
    """/clear 때만 문구를 만들고 한 번 표시하면 지운다."""
    # given
    main = env[0] / "s1.jsonl"
    write_transcript(main, "a")
    # when
    token_usage.session_end({"transcript_path": str(main), "reason": "other"})
    after_exit = token_usage.session_start()
    token_usage.session_end({"transcript_path": str(main), "reason": "clear"})
    first, second = token_usage.session_start(), token_usage.session_start()
    # then
    assert after_exit is None
    assert "합계 1,111" in first
    assert second is None


def test_limits_show_remaining_and_skip_expired(env):
    """잔여 비율을 보여주고 초기화 시각이 지난 값은 뺀다."""
    # given
    env[1].mkdir()
    limits = {
        "five_hour": {"used_percentage": 38, "resets_at": 2000},
        "seven_day": {"used_percentage": 50, "resets_at": 500},
    }
    (env[1] / "limits.json").write_text(json.dumps(limits), encoding="utf-8")
    # when
    text = token_usage.limits_text(now=1000)
    # then
    assert "5시간 62%" in text
    assert "주간" not in text


def test_limits_missing_file_is_empty(env):
    """한도 파일이 없으면 빈 문자열을 반환한다."""
    # when
    text = token_usage.limits_text(now=1000)
    # then
    assert text == ""


def test_store_has_no_conversation_content(env):
    """누적 파일에 대화 내용을 저장하지 않는다."""
    # given
    write_transcript(env[0] / "s1.jsonl", "a")
    # when
    token_usage.report()
    # then
    assert "비밀" not in token_usage.store_path().read_text(encoding="utf-8")
