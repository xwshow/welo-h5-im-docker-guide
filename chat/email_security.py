"""Email verify codes, simple math captcha, and session flush helpers."""

from __future__ import annotations

import random
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.utils import timezone

from .models import Profile

User = get_user_model()

CODE_TTL_SECONDS = 600
SEND_COOLDOWN_SECONDS = 60
FAIL_CAPTCHA_AFTER = 3
def _support_tg() -> str:
    from django.conf import settings

    return (getattr(settings, "ACCOUNT_SUPPORT_TG", "") or "@welo002").strip()


SUPPORT_TG = "@welo002"  # fallback; prefer settings via support_contact()


def support_contact() -> str:
    return _support_tg() or SUPPORT_TG

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(raw: str) -> str:
    return (raw or "").strip().lower()


def valid_email(raw: str) -> bool:
    return bool(EMAIL_RE.match(normalize_email(raw)))


def get_or_create_profile(user) -> Profile:
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile


def _code_key(purpose: str, target: str) -> str:
    return f"email_code:{purpose}:{target}"


def _cool_key(purpose: str, target: str) -> str:
    return f"email_cool:{purpose}:{target}"


def issue_code(purpose: str, target: str) -> str:
    code = f"{random.randint(0, 999999):06d}"
    cache.set(_code_key(purpose, target), code, CODE_TTL_SECONDS)
    cache.set(_cool_key(purpose, target), "1", SEND_COOLDOWN_SECONDS)
    return code


def send_allowed(purpose: str, target: str) -> bool:
    return cache.get(_cool_key(purpose, target)) is None


def verify_code(purpose: str, target: str, code: str) -> bool:
    expected = cache.get(_code_key(purpose, target))
    if not expected or not code:
        return False
    ok = str(expected) == str(code).strip()
    if ok:
        cache.delete(_code_key(purpose, target))
    return ok


def email_taken(email: str, exclude_user_id: int | None = None) -> bool:
    email = normalize_email(email)
    qs = Profile.objects.exclude(bound_email="").filter(bound_email=email)
    if exclude_user_id:
        qs = qs.exclude(user_id=exclude_user_id)
    return qs.exists()


def bump_fail(request, bucket: str) -> int:
    key = f"auth_fail:{bucket}:{request.META.get('REMOTE_ADDR', '0')}"
    n = int(cache.get(key) or 0) + 1
    cache.set(key, n, 1800)
    request.session[f"fail_{bucket}"] = n
    return n


def fail_count(request, bucket: str) -> int:
    return int(request.session.get(f"fail_{bucket}") or 0)


def clear_fail(request, bucket: str) -> None:
    request.session.pop(f"fail_{bucket}", None)


def needs_captcha(request, bucket: str) -> bool:
    return fail_count(request, bucket) >= FAIL_CAPTCHA_AFTER


def make_math_captcha(request) -> str:
    a, b = random.randint(1, 9), random.randint(1, 9)
    request.session["math_captcha_answer"] = str(a + b)
    return f"{a} + {b} = ?"


def check_math_captcha(request, answer: str) -> bool:
    expected = request.session.get("math_captcha_answer")
    if not expected:
        return False
    ok = str(answer).strip() == str(expected)
    if ok:
        request.session.pop("math_captcha_answer", None)
    return ok


def flush_user_sessions(user_id: int) -> None:
    now = timezone.now()
    for session in Session.objects.filter(expire_date__gte=now):
        data = session.get_decoded()
        if str(data.get("_auth_user_id")) == str(user_id):
            session.delete()


def bind_email_to_user(user, email: str) -> Profile:
    email = normalize_email(email)
    if email_taken(email, exclude_user_id=user.pk):
        raise ValueError("该邮箱已被其他账号绑定")
    profile = get_or_create_profile(user)
    profile.bound_email = email
    profile.bound_email_at = timezone.now()
    profile.save(update_fields=["bound_email", "bound_email_at"])
    return profile
