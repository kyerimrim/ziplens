import asyncio
import socket
import tempfile
import threading
import time
import weakref
from collections.abc import Iterator

import httpx
import pytest
import uvicorn
from starlette.formparsers import MultiPartParser
from starlette.requests import Request
from streamlit import runtime
from streamlit.proto.BackMsg_pb2 import BackMsg
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
from websockets.asyncio.client import connect

from frontend import api, server, upload_view
from frontend.tests.samples import Backend, open_app, widget


def test_doc03_ac5_screen_upload_stays_in_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """1MB를 넘는 화면 업로드를 디스크에 쓰지 않는다."""

    # given
    def fail(self: object) -> None:
        raise AssertionError("임시 파일")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", fail)
    body = (
        b'--b\r\nContent-Disposition: form-data; name="f"; filename="a"\r\n\r\n'
        + b"0" * (3 * 1024 * 1024)
        + b"\r\n--b--\r\n"
    )

    async def parse() -> int:
        async def receive() -> dict:
            return {"type": "http.request", "body": body, "more_body": False}

        headers = [(b"content-type", b"multipart/form-data; boundary=b")]
        request = Request({"type": "http", "headers": headers}, receive)
        form = await request.form()
        return len(await form["f"].read())

    # when
    size = asyncio.run(parse())

    # then
    assert size == 3 * 1024 * 1024
    assert MultiPartParser.spool_max_size > 10 * 1024 * 1024


def test_doc03_ac23_screen_errors_hide_input(
    backend: Backend,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture,
) -> None:
    """화면 콜백이 실패해도 입력값이 콘솔에 남지 않는다."""
    # given
    app = open_app("contract")

    def fail(body: dict) -> dict:
        raise ValueError(str(body))

    monkeypatch.setattr("frontend.api.review", fail)

    # when
    widget(app, "text_input", "contract.property_address").set_value("비밀주소").run()

    # then
    assert app.error
    assert "비밀주소" not in caplog.text + "".join(capfd.readouterr())


async def _until(socket_: object, kind: str) -> ForwardMsg:
    """원하는 종류의 메시지가 올 때까지 읽는다."""
    while True:
        message = ForwardMsg.FromString(await socket_.recv())
        if message.WhichOneof("type") == kind:
            return message


async def _upload_and_disconnect(port: int) -> str:
    """세션을 열어 파일을 올린 뒤 연결을 끊고 세션 ID를 돌려준다."""
    base = f"http://127.0.0.1:{port}"
    async with httpx.AsyncClient(base_url=base, trust_env=False) as http:
        await http.get("/_stcore/health")
        async with connect(
            f"ws://127.0.0.1:{port}/_stcore/stream",
            subprotocols=["streamlit"],
            proxy=None,
        ) as socket_:
            message = BackMsg()
            message.rerun_script.query_string = ""
            await socket_.send(message.SerializeToString())
            session = await _until(socket_, "new_session")
            session_id = session.new_session.initialize.session_id

            message = BackMsg()
            message.file_urls_request.request_id = "1"
            message.file_urls_request.file_names.append("a.pdf")
            message.file_urls_request.session_id = session_id
            await socket_.send(message.SerializeToString())
            urls = await _until(socket_, "file_urls_response")
            token = http.cookies.get("_streamlit_xsrf", "")
            response = await http.put(
                urls.file_urls_response.file_urls[0].upload_url,
                files={"a.pdf": ("a.pdf", b"%PDF-" + b"0" * 2_000_000)},
                headers={"X-Xsrftoken": token},
            )
            response.raise_for_status()
    return session_id


@pytest.fixture(scope="module")
def port() -> Iterator[int]:
    """화면 서버를 띄운다. 한 프로세스에 하나만 만들 수 있다."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        number = probe.getsockname()[1]
    web = uvicorn.Server(uvicorn.Config(server.app, port=number, log_level="error"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    try:
        while not web.started:
            time.sleep(0.1)
        yield number
    finally:
        web.should_exit = True
        thread.join(10)


@pytest.mark.integration
def test_doc03_ac30_disconnected_session_is_removed(port: int) -> None:
    """연결을 끊고 5분 안에 다른 접속 없이 세션과 파일이 없어진다."""
    # given
    session_id = asyncio.run(_upload_and_disconnect(port))
    instance = runtime.get_instance()
    files = instance.uploaded_file_mgr
    assert files.file_storage[session_id]
    info = instance._session_mgr.get_session_info(session_id)
    info.session.session_state["body"] = "가상 입력값"
    session = weakref.ref(info.session)
    del info

    def remains() -> bool:
        """세션 객체에 내용이 남았는지 확인한다."""
        found = session()
        return found is not None and bool(vars(found))

    # when
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline and (
        session_id in files.file_storage or remains()
    ):
        time.sleep(5)

    # then
    assert session_id not in files.file_storage
    assert not remains()


async def _script(socket_: object, **click: str) -> dict[str, str]:
    """(버튼을 눌러) 실행하고 끝날 때까지 그려진 버튼의 키와 ID를 모은다."""
    message = BackMsg()
    message.rerun_script.query_string = ""
    if click:
        trigger = message.rerun_script.widget_states.widgets.add()
        trigger.id = click["button"]
        trigger.trigger_value = True
    await socket_.send(message.SerializeToString())
    buttons: dict[str, str] = {}
    while True:
        received = ForwardMsg.FromString(await socket_.recv())
        kind = received.WhichOneof("type")
        if kind == "delta":
            element = received.delta.new_element
            if element.WhichOneof("type") == "button":
                buttons[element.button.id.rsplit("-", 1)[-1]] = element.button.id
            if element.WhichOneof("type") == "file_uploader":
                buttons["uploader"] = element.file_uploader.id
        # 다시 실행 요청으로 끊긴 것이면 다음 실행을 이어서 읽는다.
        if (
            kind == "script_finished"
            and received.script_finished == ForwardMsg.FINISHED_SUCCESSFULLY
        ):
            return buttons


async def _clear_during_analysis(
    port: int, values: dict, called: threading.Event
) -> tuple[float, object]:
    """분석을 시작한 뒤 '모두 지우기'를 누르고, 처음 화면까지의 시간을 잰다."""
    async with connect(
        f"ws://127.0.0.1:{port}/_stcore/stream",
        subprotocols=["streamlit"],
        proxy=None,
    ) as socket_:
        message = BackMsg()
        message.rerun_script.query_string = ""
        await socket_.send(message.SerializeToString())
        opened = await _until(socket_, "new_session")
        await _until(socket_, "script_finished")
        session_id = opened.new_session.initialize.session_id
        manager = runtime.get_instance()._session_mgr
        session = manager.get_session_info(session_id).session
        for name, value in values.items():
            session.session_state[name] = value
        buttons = await _script(socket_)

        message = BackMsg()
        message.rerun_script.query_string = ""
        trigger = message.rerun_script.widget_states.widgets.add()
        trigger.id = buttons["analyze"]
        trigger.trigger_value = True
        await socket_.send(message.SerializeToString())
        while not called.is_set():
            await asyncio.sleep(0.1)

        started = time.monotonic()
        screen = await asyncio.wait_for(_script(socket_, button=buttons["clear"]), 5)
        elapsed = time.monotonic() - started
        assert "uploader" in screen
        # 늦은 응답이 도착할 때까지 연결을 유지한다.
        await asyncio.sleep(35)
        return elapsed, session


@pytest.mark.integration
def test_rpt01_ac23_clear_during_analysis(
    port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """30초 걸리는 분석 중에 지우면 바로 처음 화면이고 늦은 응답은 버린다."""
    # given
    # AppTest는 실행 중인 서버의 Runtime을 덮어써서 세션 값을 직접 만든다.
    fake = Backend()
    extracted = fake.extract({"contract": [("a.pdf", b"")]})
    body = upload_view.combine(None, extracted, ["contract"])
    values = {"body": body, "view": {**fake.review(body), "preview": None}}
    called = threading.Event()

    def slow(body: dict) -> dict:
        called.set()
        time.sleep(30)
        return {"documents": None, "term_signals": []}

    monkeypatch.setattr(api, "analyze", slow)

    # when
    elapsed, session = asyncio.run(_clear_during_analysis(port, values, called))

    # then
    assert elapsed < 5
    state = session.session_state.filtered_state
    assert "result" not in state and "body" not in state
