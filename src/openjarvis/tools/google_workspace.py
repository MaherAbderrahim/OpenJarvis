"""Executable tools for the Google Workspace connectors.

The Google connectors (Drive, Gmail, Calendar, Contacts, Tasks) expose their
capabilities as MCP tool *specs*, but those specs were never wired to a
``BaseTool`` implementation, so the agent could not actually call them.  This
module bridges that gap: every tool below is registered in the
:class:`~openjarvis.core.registry.ToolRegistry`, takes its ``ToolSpec`` from
the owning connector (single source of truth) and executes against the same
OAuth tokens the connectors already store.

Connector imports stay lazy inside ``spec``/``execute`` — connectors import
``ToolSpec`` from this package, so a module-level import would create a
``connectors -> tools -> connectors`` cycle and could skip the registry
decorators depending on import order.
"""

from __future__ import annotations

import base64
import logging
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from openjarvis.core.registry import ToolRegistry
from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

logger = logging.getLogger(__name__)

# Keep tool output inside a sane context budget.
_MAX_OUTPUT_CHARS = 8000

# Google Workspace MIME types for the three native document formats.
_GOOGLE_MIME_BY_TYPE = {
    "document": "application/vnd.google-apps.document",
    "spreadsheet": "application/vnd.google-apps.spreadsheet",
    "presentation": "application/vnd.google-apps.presentation",
}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _truncate(text: str, limit: int = _MAX_OUTPUT_CHARS) -> str:
    """Return *text* clipped to *limit* characters with an explicit marker."""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated, {len(text) - limit} more characters]"


def _fail(tool_name: str, message: str) -> ToolResult:
    """Build a failed :class:`ToolResult` with a user-readable message."""
    return ToolResult(tool_name=tool_name, content=message, success=False)


def _connector_spec(factory: Callable[[], Any], name: str) -> ToolSpec:
    """Return the connector-owned :class:`ToolSpec` called *name*.

    The connector stays the single source of truth for tool descriptions and
    parameter schemas, so the agent-facing contract never drifts from the
    connector's own documentation.
    """
    for spec in factory().mcp_tools():
        if spec.name == name:
            return spec
    raise LookupError(f"No MCP tool spec named {name!r}")


def _rfc3339(value: Any, *, end_of_day: bool = False) -> str:
    """Return an RFC3339 timestamp for *value* in the local timezone.

    Accepts ``datetime`` objects and ISO-8601 strings (with or without a
    timezone offset).  Naive values are interpreted in local time.
    """
    if isinstance(value, datetime):
        moment = value
    else:
        text = str(value).strip()
        if not text:
            return ""
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return moment.isoformat()


# Google Workspace injects decorative entries in the calendar (birthdays,
# anniversaries, focus time, working location...). They are real API objects
# but they are not meetings, and listing them buries the actual agenda.
_DECORATIVE_EVENT_TYPES = {
    "birthday",
    "anniversary",
    "fromGmail",
    "focusTime",
    "workingLocation",
    "outOfOffice",
    "quickChat",
    "default",
}


def _is_real_event(event: Dict[str, Any]) -> bool:
    """Return ``True`` for an event that represents an actual agenda entry."""
    return str(event.get("eventType", "")) not in _DECORATIVE_EVENT_TYPES


def _is_self_placeholder(value: str) -> bool:
    """Return ``True`` when *value* means "my own address" rather than an address.

    Users say "envoie-moi un mail" or "envoie un mail a moi-meme"; the model
    then passes the words through instead of an address. Resolving the
    placeholder to the authenticated account keeps that phrasing working.
    """
    normalized = "".join(
        ch for ch in value.lower() if ch.isalnum() or ch.isspace()
    ).strip()
    return normalized in {
        "me",
        "moi",
        "moimeme",
        "moimememe",
        "myself",
        "myownaddress",
        "myemail",
        "mymail",
        "je",
        "moi meme",
        "moi-meme",
        "toi",
    }


def _resolve_self_address(to: str) -> str:
    """Replace self-references in *to* with the account's real address."""
    parts = [part.strip() for part in to.split(",") if part.strip()]
    if not any(_is_self_placeholder(part) for part in parts):
        return to
    from openjarvis.connectors.gmail import GmailConnector, _gmail_api_profile
    from openjarvis.connectors.google_auth import call_with_refresh

    connector = GmailConnector()
    profile = call_with_refresh(_gmail_api_profile, connector._credentials_path)
    own = str(profile.get("emailAddress", "")).strip()
    if not own:
        return to
    resolved = [own if _is_self_placeholder(part) else part for part in parts]
    return ", ".join(resolved)


def _format_drive_file(file_meta: Dict[str, Any]) -> str:
    """Return a one-line description of a Drive file."""
    name = file_meta.get("name", "(untitled)")
    file_id = file_meta.get("id", "")
    mime = file_meta.get("mimeType", "")
    modified = file_meta.get("modifiedTime", "")
    link = file_meta.get("webViewLink", "")
    parts = [f"- {name}"]
    if mime:
        parts.append(f"({mime})")
    if modified:
        parts.append(f"modified {modified}")
    parts.append(f"id={file_id}")
    if link:
        parts.append(link)
    return " ".join(parts)


def _format_gmail_message(message: Dict[str, Any]) -> str:
    """Return a compact readable rendering of a Gmail message."""
    from openjarvis.connectors.gmail import _decode_body, _extract_header

    payload = message.get("payload", {}) or {}
    headers = payload.get("headers", []) or []
    subject = _extract_header(headers, "Subject") or "(no subject)"
    sender = _extract_header(headers, "From") or "(unknown sender)"
    date = _extract_header(headers, "Date")
    body = _decode_body(payload)
    snippet = body.strip().replace("\n", " ")[:400]
    parts = [f"Subject: {subject}", f"From: {sender}"]
    if date:
        parts.append(f"Date: {date}")
    parts.append(f"Id: {message.get('id', '')}")
    if snippet:
        parts.append(f"Body: {snippet}")
    return "\n".join(parts)


def _format_calendar_event(event: Dict[str, Any]) -> str:
    """Return a compact readable rendering of a Calendar event."""
    from openjarvis.connectors.gcalendar import _format_event

    return _format_event(event)


def _contact_search_text(person: Dict[str, Any]) -> str:
    """Return the lower-cased searchable text of a contact."""
    chunks: List[str] = []
    for entry in person.get("names", []) or []:
        chunks.append(str(entry.get("displayName", "")))
    for entry in person.get("emailAddresses", []) or []:
        chunks.append(str(entry.get("value", "")))
    for entry in person.get("organizations", []) or []:
        chunks.append(str(entry.get("name", "")))
        chunks.append(str(entry.get("title", "")))
    for entry in person.get("phoneNumbers", []) or []:
        chunks.append(str(entry.get("value", "")))
    return " ".join(chunks).lower()


def _contact_display(person: Dict[str, Any]) -> str:
    """Return a one-line description of a contact."""
    from openjarvis.connectors.gcontacts import _format_contact

    return _format_contact(person).replace("\n", " | ")


def _contact_emails(person: Dict[str, Any]) -> List[str]:
    """Return all e-mail addresses of a contact."""
    return [
        str(entry.get("value", ""))
        for entry in person.get("emailAddresses", []) or []
        if entry.get("value")
    ]


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------


class _GoogleTool(BaseTool):
    """Base class handling credential lookup and API dispatch for Google."""

    tool_id = ""

    #: Tool prefix -> connector class path.  Resolved lazily so importing this
    #: module never pulls in the connectors (and never creates an import cycle).
    _CONNECTOR_BY_PREFIX = {
        "gdrive": ("openjarvis.connectors.gdrive", "GDriveConnector"),
        "gmail": ("openjarvis.connectors.gmail", "GmailConnector"),
        "calendar": ("openjarvis.connectors.gcalendar", "GCalendarConnector"),
        "contacts": ("openjarvis.connectors.gcontacts", "GContactsConnector"),
        "google_tasks": (
            "openjarvis.connectors.google_tasks",
            "GoogleTasksConnector",
        ),
    }

    def _connector(self) -> Any:
        """Return the connector instance owning this tool."""
        import importlib

        for prefix, (module_path, class_name) in self._CONNECTOR_BY_PREFIX.items():
            if self.tool_id.startswith(prefix):
                module = importlib.import_module(module_path)
                return getattr(module, class_name)()
        raise LookupError(f"No Google connector owns the tool {self.tool_id!r}")

    def _credentials_path(self) -> str:
        """Return the OAuth credentials file path used by the connector."""
        return str(self._connector()._credentials_path)

    def _call(self, api_fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Call a Google API helper with the shared one-shot 401 refresh."""
        from openjarvis.connectors.google_auth import call_with_refresh

        return call_with_refresh(api_fn, self._credentials_path(), *args, **kwargs)

    def _require_connection(self) -> Optional[ToolResult]:
        """Return a failure result when the connector is not authorised."""
        from openjarvis.connectors.oauth import load_tokens

        tokens = load_tokens(self._credentials_path())
        if not tokens or not (tokens.get("access_token") or tokens.get("token")):
            return _fail(
                self.tool_id,
                "Google is not authorised for this connector. "
                "Run: jarvis connect gdrive",
            )
        return None


# ---------------------------------------------------------------------------
# Google Drive
# ---------------------------------------------------------------------------


@ToolRegistry.register("gdrive_search_files")
class GDriveSearchFilesTool(_GoogleTool):
    """Search Google Drive files with a Drive query string."""

    tool_id = "gdrive_search_files"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gdrive import GDriveConnector

        return _connector_spec(GDriveConnector, "gdrive_search_files")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gdrive import _gdrive_api_list_files

        offline = self._require_connection()
        if offline is not None:
            return offline
        query = str(params.get("query", "")).strip()
        if not query:
            return _fail(self.tool_id, "A non-empty 'query' is required.")
        max_results = max(1, min(int(params.get("max_results", 20)), 100))
        try:
            payload = self._call(
                _gdrive_api_list_files,
                query=query,
                page_size=max_results,
                order_by="modifiedTime desc",
            )
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Google Drive search failed: {exc}")
        files = payload.get("files", []) or []
        if not files:
            return ToolResult(
                tool_name=self.tool_id,
                content=f"No Google Drive files matched '{query}'.",
                success=True,
                metadata={"count": 0},
            )
        body = "\n".join(_format_drive_file(item) for item in files)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"count": len(files)},
        )


@ToolRegistry.register("gdrive_get_document")
class GDriveGetDocumentTool(_GoogleTool):
    """Read the text content of a Google Drive document."""

    tool_id = "gdrive_get_document"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gdrive import GDriveConnector

        return _connector_spec(GDriveConnector, "gdrive_get_document")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gdrive import (
            _EXPORT_MIME_MAP,
            _gdrive_api_export,
            _gdrive_api_get_file,
        )

        offline = self._require_connection()
        if offline is not None:
            return offline
        file_id = str(params.get("file_id", "")).strip()
        if not file_id:
            return _fail(self.tool_id, "A 'file_id' is required.")
        try:
            meta = self._call(_gdrive_api_get_file, file_id)
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Could not read the Drive file metadata: {exc}")
        mime = meta.get("mimeType", "")
        name = meta.get("name", "(untitled)")
        export_mime = _EXPORT_MIME_MAP.get(mime, "text/plain")
        try:
            content = self._call(_gdrive_api_export, file_id, export_mime)
        except Exception:  # noqa: BLE001
            content = ""
        if not content:
            body = (
                f"File: {name} ({mime}).\n"
                "This file type cannot be exported as text — "
                "open it directly in Drive: "
                f"{meta.get('webViewLink', '')}"
            )
        else:
            body = f"File: {name} ({mime})\n\n{content}"
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"file_id": file_id, "mime_type": mime},
        )


@ToolRegistry.register("gdrive_list_recent")
class GDriveListRecentTool(_GoogleTool):
    """List recently modified Google Drive files."""

    tool_id = "gdrive_list_recent"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gdrive import GDriveConnector

        return _connector_spec(GDriveConnector, "gdrive_list_recent")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gdrive import _gdrive_api_list_files

        offline = self._require_connection()
        if offline is not None:
            return offline
        file_type = str(params.get("file_type", "")).strip().lower()
        max_results = max(1, min(int(params.get("max_results", 20)), 100))
        query = ""
        if file_type:
            mime = _GOOGLE_MIME_BY_TYPE.get(file_type)
            if mime is None:
                return _fail(
                    self.tool_id,
                    "Unknown file_type. Use 'document', 'spreadsheet' "
                    "or 'presentation'.",
                )
            query = f"mimeType = '{mime}'"
        try:
            payload = self._call(
                _gdrive_api_list_files,
                query=query,
                page_size=max_results,
                order_by="modifiedTime desc",
            )
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Google Drive listing failed: {exc}")
        files = payload.get("files", []) or []
        if not files:
            return ToolResult(
                tool_name=self.tool_id,
                content="No recent Google Drive files found.",
                success=True,
                metadata={"count": 0},
            )
        body = "\n".join(_format_drive_file(item) for item in files)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"count": len(files)},
        )


# ---------------------------------------------------------------------------
# Gmail
# ---------------------------------------------------------------------------


@ToolRegistry.register("gmail_search_emails")
class GmailSearchEmailsTool(_GoogleTool):
    """Search Gmail messages with the Gmail search syntax."""

    tool_id = "gmail_search_emails"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gmail import GmailConnector

        return _connector_spec(GmailConnector, "gmail_search_emails")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gmail import (
            _gmail_api_get_message,
            _gmail_api_list_messages,
        )

        offline = self._require_connection()
        if offline is not None:
            return offline
        query = str(params.get("query", "")).strip()
        if not query:
            return _fail(self.tool_id, "A non-empty 'query' is required.")
        max_results = max(1, min(int(params.get("max_results", 10)), 25))
        try:
            payload = self._call(
                _gmail_api_list_messages, query=query, max_results=max_results
            )
            stubs = (payload.get("messages", []) or [])[:max_results]
            blocks: List[str] = []
            for stub in stubs:
                msg_id = stub.get("id", "")
                if not msg_id:
                    continue
                try:
                    message = self._call(_gmail_api_get_message, msg_id)
                except Exception:  # noqa: BLE001
                    continue
                blocks.append(_format_gmail_message(message))
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Gmail search failed: {exc}")
        if not blocks:
            return ToolResult(
                tool_name=self.tool_id,
                content=f"No Gmail messages matched '{query}'.",
                success=True,
                metadata={"count": 0},
            )
        body = "\n\n---\n\n".join(blocks)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"count": len(blocks), "query": query},
        )


@ToolRegistry.register("gmail_get_thread")
class GmailGetThreadTool(_GoogleTool):
    """Read every message of a Gmail thread."""

    tool_id = "gmail_get_thread"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gmail import GmailConnector

        return _connector_spec(GmailConnector, "gmail_get_thread")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gmail import _gmail_api_get_thread

        offline = self._require_connection()
        if offline is not None:
            return offline
        thread_id = str(params.get("thread_id", "")).strip()
        if not thread_id:
            return _fail(self.tool_id, "A 'thread_id' is required.")
        try:
            payload = self._call(_gmail_api_get_thread, thread_id)
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Could not read the Gmail thread: {exc}")
        messages = payload.get("messages", []) or []
        if not messages:
            return ToolResult(
                tool_name=self.tool_id,
                content=f"Gmail thread {thread_id} has no messages.",
                success=True,
                metadata={"count": 0},
            )
        body = "\n\n---\n\n".join(_format_gmail_message(m) for m in messages)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"count": len(messages), "thread_id": thread_id},
        )


@ToolRegistry.register("gmail_list_unread")
class GmailListUnreadTool(_GoogleTool):
    """List unread Gmail messages, optionally restricted to one label."""

    tool_id = "gmail_list_unread"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gmail import GmailConnector

        return _connector_spec(GmailConnector, "gmail_list_unread")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gmail import (
            _gmail_api_get_message,
            _gmail_api_list_messages,
        )

        offline = self._require_connection()
        if offline is not None:
            return offline
        label = str(params.get("label", "INBOX")).strip() or "INBOX"
        max_results = max(1, min(int(params.get("max_results", 10)), 25))
        try:
            payload = self._call(
                _gmail_api_list_messages,
                query="is:unread",
                label_ids=[label],
                max_results=max_results,
            )
            stubs = (payload.get("messages", []) or [])[:max_results]
            blocks: List[str] = []
            for stub in stubs:
                msg_id = stub.get("id", "")
                if not msg_id:
                    continue
                try:
                    message = self._call(_gmail_api_get_message, msg_id)
                except Exception:  # noqa: BLE001
                    continue
                blocks.append(_format_gmail_message(message))
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Gmail listing failed: {exc}")
        if not blocks:
            return ToolResult(
                tool_name=self.tool_id,
                content=f"No unread Gmail messages in {label}.",
                success=True,
                metadata={"count": 0},
            )
        body = "\n\n---\n\n".join(blocks)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"count": len(blocks), "label": label},
        )


@ToolRegistry.register("gmail_send_email")
class GmailSendEmailTool(_GoogleTool):
    """Send an e-mail through the user's Gmail account."""

    tool_id = "gmail_send_email"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="gmail_send_email",
            description=(
                "Send an e-mail from the user's Gmail account. "
                "Confirm the recipients and the wording with the user "
                "before calling this tool."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "to": {
                        "type": "string",
                        "description": (
                            "Recipient address (comma-separated for several)"
                        ),
                    },
                    "subject": {"type": "string", "description": "E-mail subject"},
                    "body": {
                        "type": "string",
                        "description": "Plain-text body of the e-mail",
                    },
                    "cc": {
                        "type": "string",
                        "description": "Optional carbon-copy recipients",
                        "default": "",
                    },
                    "bcc": {
                        "type": "string",
                        "description": "Optional blind carbon-copy recipients",
                        "default": "",
                    },
                },
                "required": ["to", "subject", "body"],
            },
            category="communication",
        )

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gmail import _gmail_api_send_message

        offline = self._require_connection()
        if offline is not None:
            return offline
        to = str(params.get("to", "")).strip()
        subject = str(params.get("subject", "")).strip()
        body = str(params.get("body", ""))
        if not to:
            return _fail(self.tool_id, "A 'to' recipient is required.")
        if not body:
            return _fail(self.tool_id, "A non-empty 'body' is required.")
        try:
            to = _resolve_self_address(to)
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Could not resolve the recipient: {exc}")
        headers = [f"To: {to}", f"Subject: {subject}"]
        cc = str(params.get("cc", "")).strip()
        bcc = str(params.get("bcc", "")).strip()
        if cc:
            headers.append(f"Cc: {cc}")
        if bcc:
            headers.append(f"Bcc: {bcc}")
        headers.append('Content-Type: text/plain; charset="UTF-8"')
        raw = "\r\n".join(headers) + "\r\n\r\n" + body.replace("\r\n", "\n")
        encoded = base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")
        encoded = encoded.rstrip("=")
        try:
            payload = self._call(_gmail_api_send_message, encoded)
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Sending the e-mail failed: {exc}")
        message_id = payload.get("id", "")
        thread_id = payload.get("threadId", "")
        return ToolResult(
            tool_name=self.tool_id,
            content=(
                f"E-mail sent to {to} (subject: {subject}). Message id: {message_id}"
            ),
            success=True,
            metadata={"message_id": message_id, "thread_id": thread_id},
        )


@ToolRegistry.register("gmail_modify_email")
class GmailModifyEmailTool(_GoogleTool):
    """Mark a Gmail message read/unread or archive it."""

    tool_id = "gmail_modify_email"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="gmail_modify_email",
            description=(
                "Change the state of a Gmail message: mark it read, mark it "
                "unread, or archive it (remove it from the inbox)."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "message_id": {
                        "type": "string",
                        "description": "Gmail message ID",
                    },
                    "action": {
                        "type": "string",
                        "description": (
                            "One of: 'mark_read', 'mark_unread', 'archive'"
                        ),
                        "default": "mark_read",
                    },
                },
                "required": ["message_id"],
            },
            category="communication",
        )

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gmail import _gmail_api_modify_message

        offline = self._require_connection()
        if offline is not None:
            return offline
        message_id = str(params.get("message_id", "")).strip()
        action = str(params.get("action", "mark_read")).strip().lower()
        if not message_id:
            return _fail(self.tool_id, "A 'message_id' is required.")
        if action == "mark_read":
            self._call(_gmail_api_modify_message, message_id, remove_labels=["UNREAD"])
        elif action == "mark_unread":
            self._call(_gmail_api_modify_message, message_id, add_labels=["UNREAD"])
        elif action == "archive":
            self._call(_gmail_api_modify_message, message_id, remove_labels=["INBOX"])
        else:
            return _fail(
                self.tool_id,
                "Unknown action. Use 'mark_read', 'mark_unread' or 'archive'.",
            )
        return ToolResult(
            tool_name=self.tool_id,
            content=f"Message {message_id}: {action} applied.",
            success=True,
            metadata={"message_id": message_id, "action": action},
        )


# ---------------------------------------------------------------------------
# Google Calendar
# ---------------------------------------------------------------------------


@ToolRegistry.register("calendar_get_events_today")
class CalendarGetEventsTodayTool(_GoogleTool):
    """Return today's Google Calendar events."""

    tool_id = "calendar_get_events_today"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gcalendar import GCalendarConnector

        return _connector_spec(GCalendarConnector, "calendar_get_events_today")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gcalendar import _gcal_api_events_list

        offline = self._require_connection()
        if offline is not None:
            return offline
        calendar_id = str(params.get("calendar_id", "primary")).strip() or "primary"
        now = datetime.now().astimezone()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        try:
            payload = self._call(
                _gcal_api_events_list,
                calendar_id,
                time_min=_rfc3339(start),
                time_max=_rfc3339(end),
                max_results=50,
            )
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Google Calendar lookup failed: {exc}")
        events = [
            item for item in (payload.get("items", []) or []) if _is_real_event(item)
        ]
        if not events:
            return ToolResult(
                tool_name=self.tool_id,
                content="No Google Calendar event scheduled today.",
                success=True,
                metadata={"count": 0},
            )
        body = "\n\n".join(_format_calendar_event(item) for item in events)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"count": len(events)},
        )


@ToolRegistry.register("calendar_search_events")
class CalendarSearchEventsTool(_GoogleTool):
    """Search Google Calendar events by keyword."""

    tool_id = "calendar_search_events"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gcalendar import GCalendarConnector

        return _connector_spec(GCalendarConnector, "calendar_search_events")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gcalendar import _gcal_api_events_list

        offline = self._require_connection()
        if offline is not None:
            return offline
        query = str(params.get("query", "")).strip()
        if not query:
            return _fail(self.tool_id, "A non-empty 'query' is required.")
        calendar_id = str(params.get("calendar_id", "primary")).strip() or "primary"
        max_results = max(1, min(int(params.get("max_results", 20)), 50))
        try:
            payload = self._call(
                _gcal_api_events_list,
                calendar_id,
                query=query,
                max_results=max_results,
            )
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Google Calendar search failed: {exc}")
        events = payload.get("items", []) or []
        if not events:
            return ToolResult(
                tool_name=self.tool_id,
                content=f"No Google Calendar event matched '{query}'.",
                success=True,
                metadata={"count": 0},
            )
        body = "\n\n".join(_format_calendar_event(item) for item in events)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"count": len(events), "query": query},
        )


@ToolRegistry.register("calendar_next_meeting")
class CalendarNextMeetingTool(_GoogleTool):
    """Return the next upcoming meeting on Google Calendar."""

    tool_id = "calendar_next_meeting"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gcalendar import GCalendarConnector

        return _connector_spec(GCalendarConnector, "calendar_next_meeting")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gcalendar import _gcal_api_events_list

        offline = self._require_connection()
        if offline is not None:
            return offline
        calendar_id = str(params.get("calendar_id", "primary")).strip() or "primary"
        try:
            payload = self._call(
                _gcal_api_events_list,
                calendar_id,
                time_min=_rfc3339(datetime.now().astimezone()),
                max_results=10,
            )
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Google Calendar lookup failed: {exc}")
        events = payload.get("items", []) or []
        if not events:
            return ToolResult(
                tool_name=self.tool_id,
                content="No upcoming meeting on the calendar.",
                success=True,
                metadata={"count": 0},
            )
        # A "meeting" is an event that starts at a time of day. Annual
        # all-day entries (birthdays, public holidays) would otherwise fill
        # the whole answer and hide the actual meetings, so they are only
        # used when no timed event is left. Google's decorative entries
        # (birthday, focus time...) are dropped entirely.
        real = [e for e in events if _is_real_event(e)]
        timed = [e for e in real if (e.get("start") or {}).get("dateTime")]
        all_day = [e for e in real if not (e.get("start") or {}).get("dateTime")]
        chosen = (timed or all_day)[:3]
        if not chosen:
            return ToolResult(
                tool_name=self.tool_id,
                content=(
                    "No upcoming meeting on the calendar "
                    "(only decorative entries such as birthdays remain)."
                ),
                success=True,
                metadata={"count": 0},
            )
        blocks = [_format_calendar_event(event) for event in chosen]
        body = "\n\n".join(blocks)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={
                "count": len(blocks),
                "event_id": chosen[0].get("id", ""),
                "all_day": not timed,
            },
        )


@ToolRegistry.register("calendar_create_event")
class CalendarCreateEventTool(_GoogleTool):
    """Create an event on Google Calendar."""

    tool_id = "calendar_create_event"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="calendar_create_event",
            description=(
                "Create an event on the user's Google Calendar. "
                "Dates are ISO-8601 local times, e.g. '2026-03-04T15:00'. "
                "Confirm the date, time and title with the user first."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Event title"},
                    "start": {
                        "type": "string",
                        "description": "Start date-time, ISO-8601 local time",
                    },
                    "end": {
                        "type": "string",
                        "description": "End date-time, ISO-8601 local time",
                    },
                    "location": {
                        "type": "string",
                        "description": "Optional location",
                        "default": "",
                    },
                    "description": {
                        "type": "string",
                        "description": "Optional description",
                        "default": "",
                    },
                    "attendees": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional attendee e-mail addresses",
                        "default": [],
                    },
                    "calendar_id": {
                        "type": "string",
                        "description": "Calendar to write to. Defaults to 'primary'.",
                        "default": "primary",
                    },
                },
                "required": ["title", "start", "end"],
            },
            category="productivity",
        )

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gcalendar import _gcal_api_event_insert

        offline = self._require_connection()
        if offline is not None:
            return offline
        title = str(params.get("title", "")).strip()
        start = str(params.get("start", "")).strip()
        end = str(params.get("end", "")).strip()
        if not title:
            return _fail(self.tool_id, "A 'title' is required.")
        if not start or not end:
            return _fail(self.tool_id, "Both 'start' and 'end' are required.")
        calendar_id = str(params.get("calendar_id", "primary")).strip() or "primary"
        event: Dict[str, Any] = {
            "summary": title,
            "start": {"dateTime": _rfc3339(start)},
            "end": {"dateTime": _rfc3339(end)},
        }
        location = str(params.get("location", "")).strip()
        if location:
            event["location"] = location
        description = str(params.get("description", "")).strip()
        if description:
            event["description"] = description
        attendees = params.get("attendees") or []
        if isinstance(attendees, str):
            attendees = [a.strip() for a in attendees.split(",") if a.strip()]
        if attendees:
            event["attendees"] = [{"email": str(a)} for a in attendees]
        try:
            payload = self._call(_gcal_api_event_insert, calendar_id, event)
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Creating the event failed: {exc}")
        link = payload.get("htmlLink", "")
        return ToolResult(
            tool_name=self.tool_id,
            content=(
                f"Event created: {title} on {start} ({payload.get('id', '')}). {link}"
            ),
            success=True,
            metadata={"event_id": payload.get("id", ""), "html_link": link},
        )


@ToolRegistry.register("calendar_delete_event")
class CalendarDeleteEventTool(_GoogleTool):
    """Delete an event from Google Calendar."""

    tool_id = "calendar_delete_event"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="calendar_delete_event",
            description=(
                "Delete an event from the user's Google Calendar. "
                "This is destructive — confirm with the user first."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "event_id": {
                        "type": "string",
                        "description": "Google Calendar event ID",
                    },
                    "calendar_id": {
                        "type": "string",
                        "description": "Calendar to write to. Defaults to 'primary'.",
                        "default": "primary",
                    },
                },
                "required": ["event_id"],
            },
            category="productivity",
        )

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gcalendar import _gcal_api_event_delete

        offline = self._require_connection()
        if offline is not None:
            return offline
        event_id = str(params.get("event_id", "")).strip()
        if not event_id:
            return _fail(self.tool_id, "An 'event_id' is required.")
        calendar_id = str(params.get("calendar_id", "primary")).strip() or "primary"
        try:
            self._call(_gcal_api_event_delete, calendar_id, event_id)
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Deleting the event failed: {exc}")
        return ToolResult(
            tool_name=self.tool_id,
            content=f"Event {event_id} deleted from calendar {calendar_id}.",
            success=True,
            metadata={"event_id": event_id},
        )


# ---------------------------------------------------------------------------
# Google Contacts
# ---------------------------------------------------------------------------


@ToolRegistry.register("contacts_find")
class ContactsFindTool(_GoogleTool):
    """Search Google Contacts by name, e-mail or organization."""

    tool_id = "contacts_find"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gcontacts import GContactsConnector

        return _connector_spec(GContactsConnector, "contacts_find")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gcontacts import _gcontacts_api_list

        offline = self._require_connection()
        if offline is not None:
            return offline
        query = str(params.get("query", "")).strip().lower()
        max_results = max(1, min(int(params.get("max_results", 20)), 100))
        matches: List[str] = []
        try:
            page_token: Optional[str] = None
            for _ in range(5):  # at most 500 contacts scanned
                payload = self._call(_gcontacts_api_list, page_token=page_token)
                for person in payload.get("connections", []) or []:
                    if query and query not in _contact_search_text(person):
                        continue
                    matches.append(_contact_display(person))
                    if len(matches) >= max_results:
                        break
                if len(matches) >= max_results:
                    break
                page_token = payload.get("nextPageToken")
                if not page_token:
                    break
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Google Contacts lookup failed: {exc}")
        if not matches:
            return ToolResult(
                tool_name=self.tool_id,
                content=f"No Google contact matched '{query}'."
                if query
                else "No Google contact found.",
                success=True,
                metadata={"count": 0},
            )
        body = "\n".join(f"- {item}" for item in matches)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"count": len(matches)},
        )


@ToolRegistry.register("contacts_get_info")
class ContactsGetInfoTool(_GoogleTool):
    """Return the full details of one Google contact."""

    tool_id = "contacts_get_info"

    @property
    def spec(self) -> ToolSpec:
        from openjarvis.connectors.gcontacts import GContactsConnector

        return _connector_spec(GContactsConnector, "contacts_get_info")

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.gcontacts import (
            _gcontacts_api_get,
        )

        offline = self._require_connection()
        if offline is not None:
            return offline
        identifier = str(params.get("identifier", "")).strip()
        if not identifier:
            return _fail(self.tool_id, "An 'identifier' is required.")
        try:
            if identifier.startswith("people/") or identifier.startswith("c"):
                person = self._call(_gcontacts_api_get, identifier)
            else:
                person = self._resolve_by_email(identifier)
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Google Contacts lookup failed: {exc}")
        if person is None:
            return _fail(self.tool_id, f"No Google contact found for '{identifier}'.")
        from openjarvis.connectors.gcontacts import _format_contact

        body = _format_contact(person)
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate(body),
            success=True,
            metadata={"resource_name": person.get("resourceName", "")},
        )

    def _resolve_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        """Return the contact whose e-mail address matches *email*."""
        from openjarvis.connectors.gcontacts import _gcontacts_api_list

        target = email.lower()
        page_token: Optional[str] = None
        for _ in range(5):
            payload = self._call(_gcontacts_api_list, page_token=page_token)
            for person in payload.get("connections", []) or []:
                for candidate in _contact_emails(person):
                    if candidate.lower() == target:
                        return person
            page_token = payload.get("nextPageToken")
            if not page_token:
                break
        return None


# ---------------------------------------------------------------------------
# Google Tasks
# ---------------------------------------------------------------------------


@ToolRegistry.register("google_tasks_list")
class GoogleTasksListTool(_GoogleTool):
    """List the user's Google Tasks."""

    tool_id = "google_tasks_list"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="google_tasks_list",
            description=(
                "List the user's Google Tasks, grouped by task list. "
                "Can include completed tasks or restrict the result to a "
                "single task list."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "show_completed": {
                        "type": "boolean",
                        "description": "Include completed tasks",
                        "default": False,
                    },
                    "task_list": {
                        "type": "string",
                        "description": (
                            "Optional task list title to restrict the result to"
                        ),
                        "default": "",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum number of tasks to return",
                        "default": 50,
                    },
                },
                "required": [],
            },
            category="productivity",
        )

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.connectors.google_tasks import _tasks_api_get

        offline = self._require_connection()
        if offline is not None:
            return offline
        show_completed = bool(params.get("show_completed", False))
        wanted_list = str(params.get("task_list", "")).strip().lower()
        max_results = max(1, min(int(params.get("max_results", 50)), 200))
        try:
            lists_payload = self._call(_tasks_api_get, "users/@me/lists")
            lines: List[str] = []
            for task_list in lists_payload.get("items", []) or []:
                list_title = task_list.get("title", "My Tasks")
                if wanted_list and wanted_list not in list_title.lower():
                    continue
                tasks_payload = self._call(
                    _tasks_api_get,
                    f"lists/{task_list['id']}/tasks",
                    params={
                        "showCompleted": "true" if show_completed else "false",
                        "showHidden": "false",
                        "maxResults": str(max_results),
                    },
                )
                for task in tasks_payload.get("items", []) or []:
                    status = task.get("status", "needsAction")
                    if status == "completed" and not show_completed:
                        continue
                    due = task.get("due", "")
                    marker = "x" if status == "completed" else " "
                    lines.append(
                        f"[{list_title}] [{marker}] {task.get('title', '(untitled)')}"
                        + (f" — due {due}" if due else "")
                    )
                    notes = str(task.get("notes", "")).strip()
                    if notes:
                        lines.append(f"    {notes[:300]}")
                    if len(lines) >= max_results:
                        break
                if len(lines) >= max_results:
                    break
        except Exception as exc:  # noqa: BLE001
            return _fail(self.tool_id, f"Google Tasks lookup failed: {exc}")
        if not lines:
            return ToolResult(
                tool_name=self.tool_id,
                content="No Google Tasks found.",
                success=True,
                metadata={"count": 0},
            )
        return ToolResult(
            tool_name=self.tool_id,
            content=_truncate("\n".join(lines)),
            success=True,
            metadata={"count": len(lines)},
        )


__all__ = [
    "GDriveSearchFilesTool",
    "GDriveGetDocumentTool",
    "GDriveListRecentTool",
    "GmailSearchEmailsTool",
    "GmailGetThreadTool",
    "GmailListUnreadTool",
    "GmailSendEmailTool",
    "GmailModifyEmailTool",
    "CalendarGetEventsTodayTool",
    "CalendarSearchEventsTool",
    "CalendarNextMeetingTool",
    "CalendarCreateEventTool",
    "CalendarDeleteEventTool",
    "ContactsFindTool",
    "ContactsGetInfoTool",
    "GoogleTasksListTool",
]
