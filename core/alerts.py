"""Alerts (spec section 9): watchlists -> Telegram / e-mail / signed webhook. Channels that aren't configured are
skipped and logged, never fatal. Every send is de-duplicated through alert_log.dedupe_key."""
import hashlib
import hmac
import json
import smtplib
from email.message import EmailMessage

import httpx

from core import config, netsafe
from core.models import AlertLog, Watchlist
from core.scoring import TIER_RANK


class Channels:
    def __init__(self, transport=None, smtp_factory=None):
        self.transport = transport
        self.smtp_factory = smtp_factory or (lambda: smtplib.SMTP(config.get("SMTP_HOST"),
                                                                    int(config.get("SMTP_PORT", "587")), timeout=20))

    def telegram(self, chat_id, text):
        token = config.get("TELEGRAM_BOT_TOKEN")
        if not token or not chat_id:
            return False, "telegram not configured"
        try:
            with httpx.Client(transport=self.transport, timeout=15, trust_env=config.EGRESS == "proxy") as c:
                r = c.post(f"https://api.telegram.org/bot{token}/sendMessage",
                           json={"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True})
            return r.status_code == 200, f"telegram {r.status_code}"
        except httpx.HTTPError as e:
            return False, f"telegram error {type(e).__name__}"

    def email(self, to, subject, text):
        if not config.get("SMTP_HOST") or not to:
            return False, "email not configured"
        msg = EmailMessage()
        msg["From"] = config.get("ALERT_EMAIL_FROM", f"alerts@{config.DOMAIN}")
        msg["To"], msg["Subject"] = to, subject
        msg.set_content(text)
        try:
            with self.smtp_factory() as s:
                if config.get("SMTP_STARTTLS", "1") == "1":
                    s.starttls()
                if config.get("SMTP_USER"):
                    s.login(config.get("SMTP_USER"), config.get("SMTP_PASSWORD", ""))
                s.send_message(msg)
            return True, "email sent"
        except Exception as e:  # noqa: BLE001
            return False, f"email error {type(e).__name__}"

    def webhook(self, url, payload):
        try:
            u, host, port = netsafe.check_url(url)
            if self.transport is None and config.EGRESS == "direct":
                netsafe.resolve_public(host, port)
        except netsafe.BlockedURL as e:
            return False, f"webhook blocked: {e}"
        body = json.dumps(payload, default=str).encode()
        headers = {"Content-Type": "application/json"}
        if config.get("WEBHOOK_SECRET"):
            headers["X-Suite-Signature"] = hmac.new(config.get("WEBHOOK_SECRET").encode(), body,
                                                    hashlib.sha256).hexdigest()
        try:
            with httpx.Client(transport=self.transport, timeout=15, follow_redirects=False,
                              trust_env=config.EGRESS == "proxy") as c:
                r = c.post(str(u), content=body, headers=headers)
            return 200 <= r.status_code < 300, f"webhook {r.status_code}"
        except httpx.HTTPError as e:
            return False, f"webhook error {type(e).__name__}"


def notify_admin(text, channels=None, session=None, dedupe_key=None):
    """Telegram to Kozi (TELEGRAM_ADMIN_CHAT_ID). With a session + key, sends at most once per key."""
    if session is not None and dedupe_key:
        if session.query(AlertLog).filter_by(dedupe_key=dedupe_key).first():
            return False, "duplicate"
    ok, detail = (channels or Channels()).telegram(config.get("TELEGRAM_ADMIN_CHAT_ID"), text)
    if session is not None and dedupe_key:
        session.add(AlertLog(dedupe_key=dedupe_key[:200], channel="telegram", ok=ok, detail=detail))
        session.flush()
    return ok, detail


def _matches(w, ev):
    if w.triggers and ev["type"] not in w.triggers:
        return False
    if ev["type"] == "case_tier" and TIER_RANK.get(ev.get("tier"), 0) < TIER_RANK.get(w.min_tier, 2):
        return False
    v = str(w.value)
    if w.kind == "any":
        return True
    if w.kind in ("entity", "buyer", "politician", "company"):
        return v in {str(x) for x in ev.get("entity_ids", [])}
    if w.kind == "region":
        return v.lower() in {str(x).lower() for x in ev.get("regions", [])}
    if w.kind == "cpv":
        return any(str(c).startswith(v) for c in ev.get("cpv", []))
    if w.kind == "programme":
        return v.lower() == str(ev.get("programme", "")).lower()
    if w.kind == "site":
        return v in {str(x) for x in ev.get("site_ids", [])}
    return False


def dispatch(session, ev, channels=None):
    """ev: {type, key, text, subject?, tier?, entity_ids?, regions?, cpv?, programme?, site_ids?, url?}"""
    channels = channels or Channels()
    sent = []
    for w in session.query(Watchlist).filter_by(active=True):
        if not _matches(w, ev):
            continue
        for ch, target in (w.channels or {}).items():
            key = f"{w.id}:{ev['type']}:{ev['key']}:{ch}"[:200]
            if session.query(AlertLog).filter_by(dedupe_key=key).first():
                continue
            if ch == "telegram":
                ok, detail = channels.telegram(target, ev["text"])
            elif ch == "email":
                ok, detail = channels.email(target, ev.get("subject", "Suite alert"), ev["text"])
            elif ch == "webhook":
                ok, detail = channels.webhook(target, {k: v for k, v in ev.items() if k != "text"} | {"text": ev["text"]})
            else:
                ok, detail = False, f"unknown channel {ch}"
            log = AlertLog(dedupe_key=key, watchlist_id=w.id, channel=ch, ok=ok, detail=detail)
            session.add(log)
            sent.append(log)
    session.flush()
    return sent
