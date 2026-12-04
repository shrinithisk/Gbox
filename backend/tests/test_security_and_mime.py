import pytest

from app.core.security import (
    create_oauth_state,
    decrypt_token,
    encrypt_token,
    verify_oauth_state,
)
from app.services.mime_parser import parse_gmail_message
from tests.conftest import encode_b64url


def test_token_encryption_roundtrip():
    secret_refresh = "1//0gExampleRefreshToken"
    encrypted = encrypt_token(secret_refresh)
    assert encrypted != secret_refresh
    assert decrypt_token(encrypted) == secret_refresh


def test_oauth_state_roundtrip_and_tamper_rejection():
    state = create_oauth_state({"nonce": "abc123"})
    decoded = verify_oauth_state(state)
    assert decoded["nonce"] == "abc123"

    with pytest.raises(ValueError):
        verify_oauth_state(state + "tampered")


def test_parse_multipart_prefers_plain_text():
    raw_msg = {
        "id": "msg_1",
        "threadId": "thread_1",
        "labelIds": ["INBOX", "UNREAD"],
        "snippet": "Submit report by Friday",
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [
                {"name": "From", "value": "Prof. Rao <rao@uni.edu>"},
                {"name": "To", "value": "student@uni.edu"},
                {"name": "Subject", "value": "Assignment 3 Deadline"},
                {"name": "Date", "value": "Thu, 03 Dec 2026 10:00:00 +0000"},
            ],
            "parts": [
                {
                    "mimeType": "text/plain",
                    "body": {
                        "data": encode_b64url("Hi,\n\nPlease submit Assignment 3 by Friday 5 PM.")
                    },
                },
                {
                    "mimeType": "text/html",
                    "body": {
                        "data": encode_b64url("<p>HTML version</p>")
                    },
                },
            ],
        },
    }

    parsed = parse_gmail_message(raw_msg)
    assert parsed.gmail_message_id == "msg_1"
    assert parsed.gmail_thread_id == "thread_1"
    assert parsed.sender == "Prof. Rao <rao@uni.edu>"
    assert parsed.recipients == ["student@uni.edu"]
    assert parsed.subject == "Assignment 3 Deadline"
    assert "Please submit Assignment 3 by Friday 5 PM." in parsed.clean_body
    assert "HTML version" not in parsed.clean_body
    assert parsed.is_unread is True


def test_parse_html_fallback_strips_scripts_and_tags():
    raw_msg = {
        "id": "msg_2",
        "threadId": "thread_2",
        "labelIds": ["INBOX"],
        "internalDate": "1796292000000",
        "payload": {
            "mimeType": "text/html",
            "headers": [
                {"name": "From", "value": "noreply@acme.com"},
                {"name": "Subject", "value": ""},
            ],
            "body": {
                "data": encode_b64url(
                    "<html><head><style>body{color:red}</style></head>"
                    "<body><script>alert(1)</script><div>Interview scheduled for Monday.</div></body></html>"
                )
            },
        },
    }

    parsed = parse_gmail_message(raw_msg)
    assert parsed.subject == "(No Subject)"
    assert parsed.clean_body == "Interview scheduled for Monday."
    assert parsed.is_unread is False
    assert parsed.received_at is not None
