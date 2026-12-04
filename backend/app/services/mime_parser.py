import base64
import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import getaddresses, parsedate_to_datetime
from typing import Any

from bs4 import BeautifulSoup


@dataclass(slots=True)
class ParsedEmail:
    """Normalized representation of a Gmail API message payload."""

    gmail_message_id: str
    gmail_thread_id: str
    sender: str
    recipients: list[str]
    subject: str
    snippet: str
    clean_body: str
    received_at: datetime | None
    gmail_labels: list[str]
    html_body: str | None = None
    attachments: list[dict[str, Any]] = field(default_factory=list)
    is_unread: bool = True
    is_starred: bool = False
    is_archived: bool = False
    is_trashed: bool = False
    folder: str = "inbox"


def _decode_base64url(data: str) -> str:
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    raw_bytes = base64.urlsafe_b64decode(padded.encode("ascii"))
    return raw_bytes.decode("utf-8", errors="replace")


def _sanitize_html_for_display(raw_html: str) -> str:
    """Strip executable scripts/handlers while preserving email layout and styling."""
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "iframe", "object", "embed", "noscript", "base"]):
        tag.decompose()
    for tag in soup.find_all(True):
        for attr in list(tag.attrs):
            attr_lower = attr.lower()
            val = tag.attrs.get(attr)
            if attr_lower.startswith("on"):
                del tag.attrs[attr]
            elif attr_lower in {"href", "src"} and isinstance(val, str):
                if val.strip().lower().startswith("javascript:"):
                    del tag.attrs[attr]
    return str(soup)


def _html_to_clean_text(raw_html: str) -> str:
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "head", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    return _normalize_whitespace(text)


def _normalize_whitespace(text: str) -> str:
    text = html.unescape(text)
    lines = [line.strip() for line in text.splitlines()]
    cleaned_lines: list[str] = []
    blank_streak = 0
    for line in lines:
        if not line:
            blank_streak += 1
            if blank_streak <= 1:
                cleaned_lines.append("")
        else:
            blank_streak = 0
            cleaned_lines.append(re.sub(r"[ \t]+", " ", line))
    return "\n".join(cleaned_lines).strip()


def _extract_body_and_attachments(
    payload: dict[str, Any],
) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    """Recursively collect plain-text, HTML segments, and attachment metadata."""
    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[dict[str, Any]] = []

    mime_type = (payload.get("mimeType") or "").lower()
    filename = str(payload.get("filename") or "").strip()
    body = payload.get("body") or {}
    body_data = body.get("data")

    if filename:
        attachments.append(
            {
                "filename": filename,
                "mime_type": mime_type or "application/octet-stream",
                "size_bytes": int(body.get("size") or 0),
            }
        )
    elif body_data:
        decoded = _decode_base64url(body_data)
        if mime_type == "text/plain":
            plain_parts.append(decoded)
        elif mime_type == "text/html":
            html_parts.append(decoded)
        elif not payload.get("parts"):
            plain_parts.append(decoded)

    for part in payload.get("parts") or []:
        sub_plain, sub_html, sub_att = _extract_body_and_attachments(part)
        plain_parts.extend(sub_plain)
        html_parts.extend(sub_html)
        attachments.extend(sub_att)

    return plain_parts, html_parts, attachments


def _parse_received_at(date_header: str, internal_date_ms: str | None) -> datetime | None:
    if date_header:
        try:
            dt = parsedate_to_datetime(date_header)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except (TypeError, ValueError):
            pass

    if internal_date_ms:
        try:
            return datetime.fromtimestamp(int(internal_date_ms) / 1000.0, tz=timezone.utc)
        except (TypeError, ValueError):
            pass

    return None


def _parse_recipients(headers: dict[str, str]) -> list[str]:
    raw_targets = [headers.get("to", ""), headers.get("cc", "")]
    parsed = [addr for _, addr in getaddresses(raw_targets) if addr]
    return list(dict.fromkeys(parsed))


def _derive_folder_flags(labels: list[str]) -> tuple[str, bool, bool, bool, bool]:
    label_set = set(labels)
    is_unread = "UNREAD" in label_set
    is_starred = "STARRED" in label_set
    is_trashed = "TRASH" in label_set
    is_sent = "SENT" in label_set and "INBOX" not in label_set
    is_archived = not is_trashed and not is_sent and "INBOX" not in label_set

    if is_trashed:
        folder = "trash"
    elif is_sent:
        folder = "sent"
    elif is_archived:
        folder = "archived"
    else:
        folder = "inbox"

    return folder, is_unread, is_starred, is_archived, is_trashed


def parse_gmail_message(raw_msg: dict[str, Any]) -> ParsedEmail:
    """Convert a raw Gmail API message JSON dict into a clean ParsedEmail."""
    payload = raw_msg.get("payload") or {}
    headers_list = payload.get("headers") or []
    headers = {
        str(h.get("name", "")).lower(): str(h.get("value", ""))
        for h in headers_list
        if h.get("name")
    }

    plain_parts, html_parts, attachments = _extract_body_and_attachments(payload)
    html_body: str | None = None
    if html_parts:
        html_body = _sanitize_html_for_display("\n".join(html_parts))

    if plain_parts:
        clean_body = _normalize_whitespace("\n".join(plain_parts))
    elif html_parts:
        clean_body = _html_to_clean_text("\n".join(html_parts))
    else:
        clean_body = _normalize_whitespace(raw_msg.get("snippet") or "")

    labels = [str(lbl) for lbl in (raw_msg.get("labelIds") or [])]
    folder, is_unread, is_starred, is_archived, is_trashed = _derive_folder_flags(labels)

    return ParsedEmail(
        gmail_message_id=str(raw_msg["id"]),
        gmail_thread_id=str(raw_msg.get("threadId") or raw_msg["id"]),
        sender=headers.get("from", "").strip(),
        recipients=_parse_recipients(headers),
        subject=headers.get("subject", "").strip() or "(No Subject)",
        snippet=html.unescape(str(raw_msg.get("snippet") or "")),
        clean_body=clean_body,
        html_body=html_body,
        received_at=_parse_received_at(
            headers.get("date", ""), raw_msg.get("internalDate")
        ),
        gmail_labels=labels,
        attachments=attachments,
        is_unread=is_unread,
        is_starred=is_starred,
        is_archived=is_archived,
        is_trashed=is_trashed,
        folder=folder,
    )
