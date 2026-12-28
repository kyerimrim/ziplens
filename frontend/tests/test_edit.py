from frontend.tests.samples import Backend, open_app, widget


def test_doc03_ac27_add_and_remove(backend: Backend) -> None:
    """새 ID는 다음 번호이고 특약 번호는 다시 매긴다."""
    # given
    app = open_app("contract", "registry")

    # when
    widget(app, "button", "del:landlord-2").click().run()
    widget(app, "button", "add:landlords").click().run()
    widget(app, "button", "none:mortgages").click().run()
    widget(app, "button", "add:owners").click().run()
    widget(app, "button", "delterm:1").click().run()

    # then
    body = app.session_state["body"]
    assert [p["party_id"] for p in body["contract"]["landlords"]] == [
        "landlord-1",
        "landlord-3",
    ]
    assert body["registry"]["mortgages"]["value"] == []
    assert body["registry"]["owners"]["confirmed"] is False
    terms = body["contract"]["special_terms"]["value"]
    assert [(t["number"], t["text"]) for t in terms] == [
        (1, "특약 내용 1"),
        (2, "특약 내용 3"),
    ]
