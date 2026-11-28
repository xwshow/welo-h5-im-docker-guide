"""Brevo Transactional HTTP API (not SMTP)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from django.conf import settings


class MailNotConfigured(Exception):
    """Missing BREVO_API_KEY or BREVO_SENDER_EMAIL."""


class MailSendError(Exception):
    """Brevo API rejected the request."""


def brevo_configured() -> bool:
    key = (getattr(settings, "BREVO_API_KEY", "") or "").strip()
    sender = (getattr(settings, "BREVO_SENDER_EMAIL", "") or "").strip()
    return bool(key and sender and key.startswith("xkeysib-"))


def send_transactional_email(*, to_email: str, subject: str, text: str, html: str = "") -> None:
    if not brevo_configured():
        raise MailNotConfigured("邮件服务暂未开通")
    api_key = settings.BREVO_API_KEY.strip()
    sender_email = settings.BREVO_SENDER_EMAIL.strip()
    sender_name = (getattr(settings, "BREVO_SENDER_NAME", "") or "WeloIM Demo").strip()
    payload = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to_email.strip().lower()}],
        "subject": subject,
        "textContent": text,
    }
    if html:
        payload["htmlContent"] = html
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=body,
        method="POST",
        headers={
            "accept": "application/json",
            "content-type": "application/json",
            "api-key": api_key,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status not in (200, 201, 202):
                raise MailSendError(f"Brevo HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:300]
        raise MailSendError(f"Brevo 发送失败: {exc.code} {detail}") from exc
    except urllib.error.URLError as exc:
        raise MailSendError(f"无法连接邮件服务: {exc.reason}") from exc


def send_code_email(*, to_email: str, code: str, purpose: str) -> None:
    site = (getattr(settings, "BREVO_SITE_URL", "") or "https://www.weloim.com").rstrip("/")
    if purpose == "bind":
        subject = "绑定邮箱验证码"
        action = "绑定邮箱"
    else:
        subject = "重置密码验证码"
        action = "重置密码"
    text = (
        f"您正在进行{action}，验证码：{code}\n"
        f"10 分钟内有效，请勿泄露给他人。\n"
        f"站点：{site}\n"
    )
    html = (
        f"<p>您正在进行<strong>{action}</strong>。</p>"
        f"<p>验证码：<strong style='font-size:20px'>{code}</strong></p>"
        f"<p>10 分钟内有效。如非本人操作请忽略。</p>"
        f"<p><a href='{site}'>{site}</a></p>"
    )
    send_transactional_email(to_email=to_email, subject=subject, text=text, html=html)
