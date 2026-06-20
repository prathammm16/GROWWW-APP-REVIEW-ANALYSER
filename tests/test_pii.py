"""Unit tests for PII scrubbing."""

from pulse.preprocessing.pii import REDACTED, scrub_text


def test_scrub_email():
    text = "Contact me at user@example.com for help"
    assert "user@example.com" not in scrub_text(text)
    assert REDACTED in scrub_text(text)


def test_scrub_indian_phone():
    text = "Call me on +919876543210 please"
    assert "9876543210" not in scrub_text(text)
    assert REDACTED in scrub_text(text)


def test_scrub_pan():
    text = "My PAN is ABCDE1234F attached"
    assert "ABCDE1234F" not in scrub_text(text.upper())
    assert REDACTED in scrub_text(text)


def test_scrub_upi():
    text = "Paid via rahul@ybl failed"
    assert "rahul@ybl" not in scrub_text(text)
    assert REDACTED in scrub_text(text)


def test_scrub_long_account_number():
    text = "Account 12345678901234 issue"
    assert "12345678901234" not in scrub_text(text)
    assert REDACTED in scrub_text(text)
