---
name: token-prcheck
description: 이 프로젝트에서 쓴 Claude Code 토큰을 전체·모델별·날짜별로 보여준다.
disable-model-invocation: true
allowed-tools: Bash(python "${CLAUDE_SKILL_DIR}/scripts/token_usage.py" report)
---

# token-prcheck

- `# 결과` 아래 내용만 고치거나 해석하지 말고 그대로 출력한다. 다른 도구는 쓰지 않는다.
- 이후 사용자가 설정이나 PC 합산 방법을 물으면 [setup.md](setup.md)를 읽고 답한다.

# 결과

!`python "${CLAUDE_SKILL_DIR}/scripts/token_usage.py" report`
