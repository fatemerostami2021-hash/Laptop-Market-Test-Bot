from app.services.seller import make_link, read_token


def test_seller_link_is_signed(monkeypatch):
    monkeypatch.setenv("PANEL_SESSION_SECRET", "s" * 40)
    token = make_link(42).split("#seller=")[1]
    assert read_token(token) == 42
    assert read_token("x" + token) is None
