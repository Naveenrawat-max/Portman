"""Shared test helpers.

Test passwords are generated once per test run so no password-looking literal lives in the
repository. They satisfy the project's password validators (length, not numeric, not common).
"""
import secrets


def make_password():
    """A strong random password: letters, digits and punctuation, 20+ characters."""
    return f'Pw-{secrets.token_urlsafe(15)}-9!'


PASSWORD = make_password()
NEW_PASSWORD = make_password()
WEAK_PASSWORD = '1' * 8   # numeric only: rejected by the validators, used for negative tests
WRONG_PASSWORD = make_password()   # a valid-looking password that is not anyone's
