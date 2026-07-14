"""Lightweight unit checks (no FastAPI test client required)."""
from app.config import Settings
from app.mail import build_kumo_payload, parse_from
from app.models import SendEmailRequest


def test_parse_from():
    name, email = parse_from("Acme <hello@example.com>")
    assert email == "hello@example.com"
    assert name == "Acme"


def test_build_payload():
    s = Settings(api_keys="k", allowed_domains="example.com")
    req = SendEmailRequest(
        **{
            "from": "Hello <hello@example.com>",
            "to": ["a@b.com"],
            "subject": "s",
            "text": "hi",
        }
    )
    p = build_kumo_payload(req, s, "mid-1")
    assert p["envelope_sender"] == "bounce@example.com"
    assert p["recipients"][0]["email"] == "a@b.com"
    assert "Subject" in p["content"]["headers"]


def test_domain_denied():
    s = Settings(api_keys="k", allowed_domains="other.com")
    req = SendEmailRequest(
        **{"from": "x@example.com", "to": ["a@b.com"], "subject": "s", "text": "hi"}
    )
    try:
        build_kumo_payload(req, s, "mid")
        assert False, "expected PermissionError"
    except PermissionError:
        pass


if __name__ == "__main__":
    test_parse_from()
    test_build_payload()
    test_domain_denied()
    print("ok")
