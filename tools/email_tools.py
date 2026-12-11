"""Email over IMAP/SMTP with an app password.

Reading is read-only (BODY.PEEK leaves messages unread). Every action that
changes something (send, reply, mark read, trash) needs the user's approval.
"""
import email
import imaplib
import smtplib
from email import policy
from email.message import EmailMessage
from email.utils import getaddresses, make_msgid, parseaddr

import config
from .registry import tool
from .web import html_to_text

IS_GMAIL = "gmail" in config.IMAP_HOST
TRASH = "[Gmail]/Trash" if IS_GMAIL else "Trash"
ALL_MAIL = "[Gmail]/All Mail"

# IMAP uids only mean something inside one folder. Inbox uids are plain numbers;
# uids from Gmail's All Mail (used by search) get an "a" prefix.


def _ref(uid):
    uid = str(uid).strip()
    if uid.startswith("a"):
        return ALL_MAIL, uid[1:]
    return "INBOX", uid


def _check_setup():
    if not (config.EMAIL_ADDRESS and config.EMAIL_APP_PASSWORD):
        raise RuntimeError("Email is not set up. Add EMAIL_ADDRESS and EMAIL_APP_PASSWORD to .env "
                           "(see README).")


def _imap(folder="INBOX", readonly=True):
    _check_setup()
    conn = imaplib.IMAP4_SSL(config.IMAP_HOST)
    conn.login(config.EMAIL_ADDRESS, config.EMAIL_APP_PASSWORD)
    status, _ = conn.select(f'"{folder}"', readonly=readonly)
    if status != "OK":
        conn.logout()
        raise RuntimeError(f"Couldn't open mail folder {folder}.")
    return conn


def _fetch(conn, uid):
    status, data = conn.uid("fetch", uid, "(BODY.PEEK[])")
    if status != "OK" or not data or data[0] is None or not isinstance(data[0], tuple):
        return None
    return email.message_from_bytes(data[0][1], policy=policy.default)


def _body_text(msg):
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        text = part.get_content()
    except Exception:
        return ""
    return html_to_text(text) if part.get_content_type() == "text/html" else text.strip()


def _summary(uid, msg, snippet_len=300):
    return {"uid": uid, "from": str(msg["from"]), "subject": str(msg["subject"] or "(no subject)"),
            "date": str(msg["date"]), "snippet": _body_text(msg)[:snippet_len]}


def _search(conn, criteria, count, prefix=""):
    status, data = conn.uid("search", None, *criteria)
    if status != "OK":
        return []
    uids = data[0].split()[-max(1, min(int(count), 25)):]
    out = []
    for uid in reversed(uids):  # newest first
        uid = uid.decode()
        msg = _fetch(conn, uid)
        if msg:
            out.append(_summary(prefix + uid, msg))
    return out


@tool("check_inbox", "List recent emails (newest first) with sender, subject, date and a snippet. "
      "Use this to summarise, prioritise or analyse the inbox. Does not mark anything as read.",
      {"count": {"type": "integer", "description": "How many emails (max 25), default 10"},
       "unread_only": {"type": "boolean", "description": "Only unread emails, default true"}})
def check_inbox(count=10, unread_only=True):
    conn = _imap()
    try:
        return _search(conn, ["UNSEEN" if unread_only else "ALL"], count) or "No matching emails."
    finally:
        conn.logout()


@tool("search_emails", "Search emails by keywords, sender or subject. On Gmail, Gmail search "
      "syntax works, e.g. 'from:amazon newer_than:7d'.",
      {"query": {"type": "string"}, "count": {"type": "integer"}}, ["query"])
def search_emails(query, count=10):
    conn = _imap(ALL_MAIL if IS_GMAIL else "INBOX")
    try:
        q = query.replace('"', "")
        if IS_GMAIL:
            return _search(conn, ["X-GM-RAW", f'"{q}"'], count, prefix="a") or "No matching emails."
        return _search(conn, ["TEXT", f'"{q}"'], count) or "No matching emails."
    finally:
        conn.logout()


@tool("read_email", "Read the full text of one email by its uid (from check_inbox or search_emails).",
      {"uid": {"type": "string"}}, ["uid"])
def read_email(uid):
    folder, num = _ref(uid)
    conn = _imap(folder)
    try:
        msg = _fetch(conn, num)
        if not msg:
            return "No email with that uid."
        info = _summary(uid, msg, 0)
        info.pop("snippet")
        info["to"] = str(msg["to"])
        info["attachments"] = [p.get_filename() for p in msg.iter_attachments() if p.get_filename()]
        info["body"] = _body_text(msg)[:8000]
        return info
    finally:
        conn.logout()


def _send(to, subject, body, in_reply_to=None, references=None):
    _check_setup()
    msg = EmailMessage()
    msg["From"] = config.EMAIL_ADDRESS
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid()
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = f"{references or ''} {in_reply_to}".strip()
    msg.set_content(body)
    with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as s:
        s.login(config.EMAIL_ADDRESS, config.EMAIL_APP_PASSWORD)
        s.send_message(msg)


@tool("send_email", "Send a new email. ONLY when the user explicitly asks to send one. "
      "The user sees the full email and must approve it.",
      {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
      ["to", "subject", "body"],
      confirm=lambda a: f"SEND EMAIL\n  To: {a.get('to')}\n  Subject: {a.get('subject')}\n"
                        f"  ---\n{a.get('body')}\n  ---")
def send_email(to, subject, body):
    _send(to, subject, body)
    return f"Email sent to {to}."


def _reply_preview(a):
    return f"REPLY to email uid {a.get('uid')}\n  ---\n{a.get('body')}\n  ---"


@tool("reply_email", "Reply to an email by uid. ONLY when the user explicitly asks to reply. "
      "The user must approve the reply text.",
      {"uid": {"type": "string"}, "body": {"type": "string"}}, ["uid", "body"],
      confirm=_reply_preview)
def reply_email(uid, body):
    folder, num = _ref(uid)
    conn = _imap(folder)
    try:
        orig = _fetch(conn, num)
    finally:
        conn.logout()
    if not orig:
        return "No email with that uid."
    reply_to = orig["reply-to"] or orig["from"]
    to = ", ".join(a for _, a in getaddresses([str(reply_to)]) if a) or parseaddr(str(orig["from"]))[1]
    subject = str(orig["subject"] or "")
    if not subject.lower().startswith("re:"):
        subject = "Re: " + subject
    _send(to, subject, body, in_reply_to=orig["message-id"], references=orig["references"])
    return f"Reply sent to {to}."


@tool("mark_email_read", "Mark an email as read. ONLY when the user asks.",
      {"uid": {"type": "string"}}, ["uid"],
      confirm=lambda a: f"Mark email uid {a.get('uid')} as read")
def mark_email_read(uid):
    folder, num = _ref(uid)
    conn = _imap(folder, readonly=False)
    try:
        conn.uid("store", num, "+FLAGS", "(\\Seen)")
    finally:
        conn.logout()
    return "Marked as read."


@tool("trash_email", "Move an email to the trash. ONLY when the user explicitly asks to delete it.",
      {"uid": {"type": "string"}}, ["uid"],
      confirm=lambda a: f"Move email uid {a.get('uid')} to TRASH")
def trash_email(uid):
    folder, num = _ref(uid)
    conn = _imap(folder, readonly=False)
    try:
        status, _ = conn.uid("copy", num, f'"{TRASH}"')
        if status != "OK":
            return "Couldn't move it to the trash."
        conn.uid("store", num, "+FLAGS", "(\\Deleted)")
        conn.expunge()
    finally:
        conn.logout()
    return "Moved to trash."
