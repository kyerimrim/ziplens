# PC별 설정과 합산

## 남은 한도 표시

한도 값은 statusline에만 전달된다. PC마다 개인 statusline 스크립트에서 stdin JSON을 `data`로 읽은 다음에 아래 코드를 한 번 추가한다. 추가하지 않으면 남은 한도만 표시되지 않는다.

```python
# 토큰 사용량 훅이 읽을 한도 저장
if data.get("rate_limits"):
    try:
        usage_dir = Path.home() / ".claude" / "token-usage"
        usage_dir.mkdir(exist_ok=True)
        (usage_dir / "limits.json").write_text(
            json.dumps(data["rate_limits"]), encoding="utf-8"
        )
    except OSError:
        pass
```

## 여러 PC 합산

1. 각 PC에서 `/token-prcheck`를 한 번 실행해 빠진 기록을 채운다.
2. 다른 PC의 `~/.claude/token-usage/ziplens/<PC이름>.jsonl`을 이 PC의 같은 폴더에 복사한다.
3. `/token-prcheck`를 다시 실행한다. 겹치는 응답은 한 번만 센다.
