"""Password hashing for the web admin panel."""
from app.admin_web.passwords import make_password_hash, verify_password


def test_scrypt_hash_verifies_only_the_correct_password():
    encoded = make_password_hash("test-only-long-password")
    assert encoded.startswith("scrypt$")
    assert verify_password("test-only-long-password", encoded)
    assert not verify_password("wrong-password", encoded)


def test_malformed_hash_is_rejected_without_exception():
    assert not verify_password("password", "not-a-hash")
