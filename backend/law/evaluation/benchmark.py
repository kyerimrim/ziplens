"""FP32·INT8의 시간과 메모리 측정: uv run python -m backend.law.evaluation.benchmark

프로젝트 루트에서 실행한다. PostgreSQL 컨테이너가 떠 있어야 하고,
가상 이미지의 글꼴(맑은 고딕) 때문에 Windows를 전제한다.
"""

import json
import subprocess
import sys
import threading
import time

import psutil

from backend.law import embedding
from backend.law.evaluation.run import INT8_DIRECTORY

DB_CONTAINER = "ziplens-db"
SHORT = "집주인이 바뀌면 나가야 하나요?"
LONG = "임차인은 계약갱신을 요구하지 않기로 하며 이의를 제기하지 않는다. " * 40
PORT = 8765


def _model(precision: str) -> embedding.BgeM3:
    if precision == "INT8":
        return embedding.BgeM3(INT8_DIRECTORY, "INT8")
    return embedding.BgeM3()


def _mb(size: int) -> int:
    return round(size / 1024**2)


def _peak_process() -> int:
    memory = psutil.Process().memory_info()
    return _mb(getattr(memory, "peak_wset", memory.rss))


def _median_ms(model: embedding.BgeM3, text: str) -> int:
    seconds = []
    for _ in range(5):
        started = time.perf_counter()
        model.embed([text])
        seconds.append(time.perf_counter() - started)
    return round(sorted(seconds)[2] * 1000)


def measure_model(precision: str) -> dict:
    """모델 크기, 읽는 시간, 추론 시간, 임베딩만 할 때의 최대 메모리."""
    model = _model(precision)
    started = time.perf_counter()
    model.embed(["가"])
    load = time.perf_counter() - started
    return {
        "size_mb": _mb(sum(f.stat().st_size for f in model.directory.iterdir())),
        "load_s": round(load, 1),
        "short_ms": _median_ms(model, SHORT),
        "long_ms": _median_ms(model, LONG),
        "peak_mb": _peak_process(),
    }


def _image() -> object:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("malgun.ttf", 28)
    for i in range(40):
        line = f"제{i + 1}조 임차인은 보증금 일억원을 계약일에 지급한다."
        draw.text((60, 40 + i * 42), line, "black", font)
    return image


def measure_system(precision: str) -> dict:
    """API, OCR, 임베딩, PostgreSQL, 화면 서버를 함께 띄운 최대 메모리."""
    import uvicorn

    from backend.document.ocr import recognize_text
    from backend.main import app

    server = uvicorn.Server(uvicorn.Config(app, port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    screen = subprocess.Popen(
        [sys.executable, "-m", "frontend.server"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    watch = "while true; do cat /sys/fs/cgroup/memory.current; sleep 0.2; done"
    database = subprocess.Popen(
        ["docker", "exec", DB_CONTAINER, "sh", "-c", watch],
        stdout=subprocess.PIPE,
        text=True,
    )
    latest = {"database": 0}

    def read_database() -> None:
        for line in database.stdout:
            latest["database"] = int(line)

    threading.Thread(target=read_database, daemon=True).start()
    peak = {"process": 0, "screen": 0, "database": 0, "total": 0}
    stop = threading.Event()

    def sample() -> None:
        while not stop.is_set():
            mine = psutil.Process().memory_info().rss
            root = psutil.Process(screen.pid)
            family = [root, *root.children(recursive=True)]
            other = sum(p.memory_info().rss for p in family)
            now = {
                "process": mine,
                "screen": other,
                "database": latest["database"],
                "total": mine + other + latest["database"],
            }
            for key, value in now.items():
                peak[key] = max(peak[key], value)
            time.sleep(0.2)

    sampler = threading.Thread(target=sample)
    sampler.start()
    errors: list[str] = []
    try:
        time.sleep(8)
        model, image = _model(precision), _image()
        recognize_text(image)
        model.embed([SHORT])

        def repeat(work: object, times: int) -> None:
            try:
                for _ in range(times):
                    work()
            except Exception as error:  # noqa: BLE001
                errors.append(type(error).__name__)

        threads = [
            threading.Thread(target=repeat, args=(lambda: recognize_text(image), 3)),
            threading.Thread(target=repeat, args=(lambda: model.embed([LONG]), 10)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        if not latest["database"] or screen.poll() is not None:
            errors.append("DB 또는 화면 서버를 측정하지 못했습니다.")
    finally:
        stop.set()
        sampler.join()
        database.kill()
        screen.terminate()
        server.should_exit = True
    return {key: _mb(value) for key, value in peak.items()} | {"errors": errors}


def main(argv: list[str]) -> None:
    if argv:
        work = {"model": measure_model, "system": measure_system}[argv[0]]
        print(json.dumps(work(argv[1]), ensure_ascii=False))
        return
    # 최대 메모리가 섞이지 않도록 측정마다 새 프로세스를 쓴다.
    for precision in ("FP32", "INT8"):
        for kind in ("model", "system"):
            command = [sys.executable, "-m", __spec__.name, kind, precision]
            done = subprocess.run(
                command, check=False, capture_output=True, encoding="utf-8"
            )
            lines = done.stdout.strip().splitlines()
            result = lines[-1] if done.returncode == 0 and lines else "실패"
            print(precision, kind, result, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
