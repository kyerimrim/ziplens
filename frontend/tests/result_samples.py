"""결과 화면 테스트의 가상 신호와 분석 응답."""

from streamlit.testing.v1 import AppTest

from frontend.tests.samples import open_app, screen_text

CHECK, HOLD, NONE = "확인 필요", "점검 보류", "신호 없음"


def evidence(
    path: str, value: str | None, confirmed: bool = True, source: str | None = None
) -> dict:
    """근거 하나를 만든다."""
    return {
        "path": path,
        "value": value,
        "source_text": source,
        "confirmed": confirmed,
    }


def article(number: str = "제6조의3", text: str = "조문 원문 글") -> dict:
    """가상 조문을 만든다."""
    return {
        "law_name": "주택임대차보호법",
        "article_number": number,
        "title": "가상 제목",
        "text": text,
        "effective_date": "2026-01-02",
        "collected_at": "2026-12-20",
        "source_url": "https://example.invalid/law",
    }


def signal(
    rule_id: str,
    target: str,
    status: str = NONE,
    items: list | None = None,
    **extra: object,
) -> dict:
    """신호 하나를 만든다."""
    return {
        "signal_id": f"{rule_id}:{target}",
        "rule_id": rule_id,
        "status": status,
        "reason_code": extra.get("code", "CODE"),
        "reason": extra.get("reason", f"{rule_id} {status} 사유"),
        "evidence": items or [],
        "articles": extra.get("articles", []),
        "explanation": extra.get("explanation"),
    }


def term(
    number: int, rule_id: str, status: str, text: str | None = None, **extra: object
) -> dict:
    """특약 신호 하나를 만든다."""
    path = f"contract.special_terms[{number}]"
    items = [evidence(path, text or f"특약 문장 {number}")]
    return signal(rule_id, path, status, items, **extra)


def documents(signals: list | None = None, **changes: object) -> dict:
    """문서 대조 결과를 만든다."""
    return {
        "signals": signals or [],
        "cancelled_rights": [],
        "analysis_date": "2026-12-29",
        "issued_date": "2026-12-28",
        "elapsed_days": 1,
        **changes,
    }


def response(docs: list | None = None, terms: list | None = None) -> dict:
    """분석 응답을 만든다."""
    return {"documents": documents(docs), "term_signals": terms or []}


def analyzed(app: AppTest | None = None) -> AppTest:
    """두 문서를 올린 화면에서 분석한다."""
    app = app or open_app("contract", "registry")
    app.button(key="analyze").click().run()
    assert not app.exception
    return app


def all_text(app: AppTest) -> str:
    """제목, 접기 이름, 버튼까지 화면의 글을 모은다."""
    texts = [screen_text(app)]
    for kind in ("title", "header", "subheader"):
        texts += [str(e.value) for e in getattr(app, kind)]
    texts += [e.label for e in [*app.expander, *app.button]]
    return "\n".join(texts)


def keys(app: AppTest) -> list[str]:
    """버튼의 키를 모은다."""
    return [b.key for b in app.button]
