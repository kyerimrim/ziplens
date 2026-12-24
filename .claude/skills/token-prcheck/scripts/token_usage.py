"""Claude Code 대화 기록에서 토큰 사용량만 뽑아 누적하고 보여준다."""

import json
import re
import socket
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
CLAUDE_DIR = Path.home() / ".claude"
TRANSCRIPTS = CLAUDE_DIR / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT))
USAGE_DIR = CLAUDE_DIR / "token-usage"
TOKEN_KEYS = {
    "input": "input_tokens",
    "output": "output_tokens",
    "cache_write": "cache_creation_input_tokens",
    "cache_read": "cache_read_input_tokens",
}


def project_name() -> str:
    """git 저장소 이름을 반환한다. PC마다 폴더 경로가 달라도 같다."""
    url = subprocess.run(
        ["git", "-C", str(ROOT), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return re.split(r"[/:\\]", url)[-1].removesuffix(".git") or ROOT.name


def store_path() -> Path:
    """이 PC의 누적 파일 경로를 반환한다."""
    return USAGE_DIR / project_name() / f"{socket.gethostname()}.jsonl"


def message_path() -> Path:
    """/clear 직후 표시할 문구의 경로를 반환한다."""
    return USAGE_DIR / project_name() / "last-session.txt"


def read_jsonl(path: Path) -> Iterable[dict]:
    """JSONL을 읽는다. 기록 중이라 잘린 줄은 건너뛴다."""
    with path.open(encoding="utf-8") as file:
        for line in file:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def read_usage(paths: Iterable[Path]) -> dict[str, dict]:
    """대화 기록에서 응답 ID별 사용량을 읽는다."""
    rows = {}
    for path in paths:
        for entry in read_jsonl(path):
            if entry.get("type") != "assistant":
                continue
            message = entry["message"]
            if message["model"] == "<synthetic>":
                continue
            usage = message["usage"]
            rows[message["id"]] = {
                "id": message["id"],
                "ts": entry["timestamp"],
                "model": message["model"],
                "session": entry["sessionId"],
                **{key: usage.get(name) or 0 for key, name in TOKEN_KEYS.items()},
            }
    return rows


def save(rows: dict[str, dict]) -> None:
    """누적 파일에 없는 응답만 덧붙인다."""
    path = store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    saved = {row["id"] for row in read_jsonl(path)} if path.exists() else set()
    with path.open("a", encoding="utf-8") as file:
        for message_id, row in rows.items():
            if message_id not in saved:
                file.write(json.dumps(row) + "\n")


def total(rows: Iterable[dict]) -> list[int]:
    """입력, 출력, 캐시 쓰기, 캐시 읽기, 합계 순서로 더한다."""
    rows = list(rows)
    counts = [sum(row[key] for row in rows) for key in TOKEN_KEYS]
    return [*counts, sum(counts)]


def limits_text(now: float) -> str:
    """statusline이 저장한 한도의 잔여 비율을 반환한다."""
    try:
        limits = json.loads((USAGE_DIR / "limits.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    parts = []
    for key, label in (("five_hour", "5시간"), ("seven_day", "주간")):
        limit = limits.get(key)
        if limit and limit["resets_at"] > now:
            reset = datetime.fromtimestamp(limit["resets_at"])
            left = 100 - limit["used_percentage"]
            parts.append(f"{label} {left:.0f}% ({reset:%m-%d %H:%M} 초기화)")
    return "남은 한도: " + " · ".join(parts) if parts else ""


def session_end(event: dict) -> None:
    """끝난 세션을 누적하고, /clear면 다음 세션에 보여줄 문구를 남긴다."""
    transcript = Path(event["transcript_path"])
    if not transcript.exists():
        return
    subagents = (transcript.with_suffix("") / "subagents").rglob("*.jsonl")
    rows = read_usage([transcript, *subagents])
    save(rows)
    if event["reason"] != "clear" or not rows:
        return
    names = ("입력", "출력", "캐시 쓰기", "캐시 읽기", "합계")
    counts = zip(names, total(rows.values()))
    lines = ["방금 세션 토큰: " + " · ".join(f"{n} {c:,}" for n, c in counts)]
    if limits := limits_text(time.time()):
        lines.append(limits)
    message_path().write_text("\n".join(lines), encoding="utf-8")


def session_start() -> str | None:
    """남겨둔 문구를 반환하고 지운다."""
    path = message_path()
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    path.unlink()
    return text


def table(title: str, groups: dict[str, list[dict]]) -> str:
    """그룹별 사용량을 Markdown 표로 만든다."""
    lines = [
        f"| {title} | 입력 | 출력 | 캐시 쓰기 | 캐시 읽기 | 합계 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, rows in groups.items():
        lines.append(f"| {name} | " + " | ".join(f"{c:,}" for c in total(rows)) + " |")
    return "\n".join(lines)


def report() -> str:
    """빠진 기록을 채운 뒤 모든 PC의 프로젝트 사용량을 표로 만든다."""
    save(read_usage(TRANSCRIPTS.rglob("*.jsonl")))
    files = sorted(store_path().parent.glob("*.jsonl"))
    rows = {row["id"]: row for path in files for row in read_jsonl(path)}
    if not rows:
        return "기록된 토큰 사용량이 없습니다."
    by_model, by_date = defaultdict(list), defaultdict(list)
    for row in sorted(rows.values(), key=lambda row: row["ts"]):
        by_model[row["model"]].append(row)
        date = datetime.fromisoformat(row["ts"]).astimezone().date()
        by_date[str(date)].append(row)
    sections = [
        f"## {project_name()} 토큰 사용량",
        f"{min(by_date)} ~ {max(by_date)} · PC {len(files)}대 · 응답 {len(rows):,}개",
        table("범위", {"전체": list(rows.values())}),
        table("모델", by_model),
        table("날짜", by_date),
        limits_text(time.time()),
    ]
    return "\n\n".join(section for section in sections if section)


def main() -> None:
    """하위 명령을 실행한다."""
    sys.stdout.reconfigure(encoding="utf-8")
    command = sys.argv[1]
    if command == "session-end":
        session_end(json.load(sys.stdin.buffer))
    elif command == "session-start":
        if text := session_start():
            print(json.dumps({"systemMessage": text}))
    elif command == "report":
        print(report())


if __name__ == "__main__":
    main()
