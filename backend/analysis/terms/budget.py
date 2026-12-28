"""점검 한 번의 남은 시간, 429 대기, 조문 보관 (R9, R10, R20)."""

import threading
from typing import Protocol

from backend.law import service
from backend.law.schemas import LawArticle


class Clock(Protocol):
    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class Budget:
    """전체 제한 시간과 계정 한도의 대기를 특약끼리 나눈다."""

    def __init__(self, timeout: float, clock: Clock) -> None:
        self.clock = clock
        self._deadline = clock.monotonic() + timeout
        self._blocked_until = 0.0
        self._lock = threading.Lock()

    def remaining(self) -> float:
        return max(self._deadline - self.clock.monotonic(), 0.0)

    @property
    def expired(self) -> bool:
        return self.remaining() <= 0

    def block(self, seconds: float) -> None:
        with self._lock:
            until = self.clock.monotonic() + seconds
            self._blocked_until = max(self._blocked_until, until)

    def wait_turn(self) -> bool:
        """429 대기가 끝날 때까지 기다린다. 전체 시간을 넘으면 False다."""
        while (delay := self._blocked_until - self.clock.monotonic()) > 0:
            if delay >= self.remaining():
                return False
            self.clock.sleep(delay)
        return True


class Articles:
    """조회에 성공한 조문은 같은 점검 안에서 다시 조회하지 않는다."""

    def __init__(self, budget: Budget) -> None:
        self._budget = budget
        self._found: dict[tuple[str, str], LawArticle] = {}
        self._locks: dict[tuple[str, str], threading.Lock] = {}

    def get(self, law_name: str, number: str) -> LawArticle | None:
        """없거나 남은 시간이 없으면 None이다. 조회 실패는 그대로 올린다."""
        key = (law_name, number)
        with self._locks.setdefault(key, threading.Lock()):
            if key not in self._found and not self._budget.expired:
                article = service.find_article(law_name, number)
                if article is not None:
                    self._found[key] = article
            return self._found.get(key)
