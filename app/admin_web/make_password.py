"""Print a scrypt password hash for PANEL_PASSWORD_HASH in .env."""
from getpass import getpass

from app.admin_web.passwords import make_password_hash


if __name__ == "__main__":
    first = getpass("Panel password: ")
    second = getpass("Repeat password: ")
    if not first or first != second:
        raise SystemExit("Passwords are empty or do not match.")
    print(make_password_hash(first))
