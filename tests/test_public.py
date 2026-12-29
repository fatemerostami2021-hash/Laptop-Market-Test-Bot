from app.services.public import clean, mask


def test_public_view_hides_contacts():
    assert mask("fatemeh") == "fa***"
    assert "0912" not in clean("T14 0912 000 0000")
    assert "@shop" not in clean("call @shop")
