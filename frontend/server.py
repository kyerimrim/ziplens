"""화면 서버 실행 파일: uv run python -m frontend.server"""

import asyncio
import gc
import logging
import weakref
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import streamlit as st
from starlette.formparsers import MultiPartParser
from streamlit import runtime

logger = logging.getLogger(__name__)

SWEEP_SECONDS = 30

# 업로드를 디스크의 임시 파일로 옮기지 않도록 파일당 한도(10MB)보다 크게 둔다.
MultiPartParser.spool_max_size = 11 * 1024 * 1024


# 저장소에서 조용히 밀려난 세션도 찾을 수 있게 지금까지 본 세션을 약하게 기억한다.
_seen: weakref.WeakSet = weakref.WeakSet()


def purge(instance: runtime.Runtime) -> None:
    """만료된 세션과 그 업로드 파일을 지운다.

    세션 저장소에는 공개된 접근 방법이 없어 내부 속성을 쓴다(streamlit 1.69).
    """
    manager = instance._session_mgr
    manager._session_storage._cache.expire()
    current = {info.session for info in manager.list_sessions()}
    for session in set(_seen) - current:
        session.shutdown()
        # Streamlit의 반복문이 마지막 세션 객체를 계속 붙들어, 내용을 직접 비운다.
        session.__dict__.clear()
        _seen.discard(session)
    _seen.update(current)
    gc.collect()


async def _sweep() -> None:
    while True:
        await asyncio.sleep(SWEEP_SECONDS)
        try:
            purge(runtime.get_instance())
        except Exception:  # noqa: BLE001
            logger.error("만료된 세션을 지우지 못했습니다.")


@asynccontextmanager
async def _lifespan(_app: object) -> AsyncIterator[None]:
    task = asyncio.create_task(_sweep())
    try:
        yield
    finally:
        task.cancel()


app = st.App(Path(__file__).with_name("app.py"), lifespan=_lifespan)

if __name__ == "__main__":
    app.run()
