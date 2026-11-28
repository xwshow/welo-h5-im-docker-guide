"""Account security: bind email + forgot password (Brevo codes)."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from . import email_security as sec
from .mail_brevo import MailNotConfigured, MailSendError, brevo_configured, send_code_email

User = get_user_model()


@login_required
def settings_home(request):
    profile = sec.get_or_create_profile(request.user)
    return render(
        request,
        "chat/settings.html",
        {
            "profile": profile,
            "mail_ok": brevo_configured(),
            "support_tg": sec.support_contact(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def bind_email(request):
    profile = sec.get_or_create_profile(request.user)
    rebind = profile.has_bound_email
    captcha_q = None
    show_captcha = sec.needs_captcha(request, "bind")

    if request.method == "GET":
        if show_captcha:
            captcha_q = sec.make_math_captcha(request)
        return render(
            request,
            "chat/bind_email.html",
            {
                "profile": profile,
                "rebind": rebind,
                "mail_ok": brevo_configured(),
                "show_captcha": show_captcha,
                "captcha_q": captcha_q,
                "support_tg": sec.support_contact(),
            },
        )

    action = (request.POST.get("action") or "").strip()
    if not brevo_configured():
        messages.error(request, "邮件服务暂未开通")
        return redirect("bind_email")

    if show_captcha and not sec.check_math_captcha(request, request.POST.get("captcha", "")):
        sec.bump_fail(request, "bind")
        messages.error(request, "验证码计算错误")
        return redirect("bind_email")

    if action == "send":
        email = sec.normalize_email(request.POST.get("email", ""))
        password = request.POST.get("password", "")
        if rebind and not request.user.check_password(password):
            sec.bump_fail(request, "bind")
            messages.error(request, "登录密码不正确")
            return redirect("bind_email")
        if not sec.valid_email(email):
            messages.error(request, "邮箱格式不正确")
            return redirect("bind_email")
        if sec.email_taken(email, exclude_user_id=request.user.pk):
            messages.error(request, "该邮箱已被其他账号绑定")
            return redirect("bind_email")
        if not sec.send_allowed("bind", f"{request.user.pk}:{email}"):
            messages.error(request, "发送太频繁，请稍后再试")
            return redirect("bind_email")
        try:
            code = sec.issue_code("bind", f"{request.user.pk}:{email}")
            send_code_email(to_email=email, code=code, purpose="bind")
        except MailNotConfigured:
            messages.error(request, "邮件服务暂未开通")
            return redirect("bind_email")
        except MailSendError as exc:
            messages.error(request, str(exc))
            return redirect("bind_email")
        request.session["pending_bind_email"] = email
        messages.success(request, "验证码已发送，请查收邮箱")
        return redirect("bind_email")

    if action == "confirm":
        email = sec.normalize_email(
            request.POST.get("email") or request.session.get("pending_bind_email", "")
        )
        code = (request.POST.get("code") or "").strip()
        password = request.POST.get("password", "")
        if rebind and not request.user.check_password(password):
            sec.bump_fail(request, "bind")
            messages.error(request, "登录密码不正确")
            return redirect("bind_email")
        if not sec.valid_email(email):
            messages.error(request, "请先获取验证码")
            return redirect("bind_email")
        if not sec.verify_code("bind", f"{request.user.pk}:{email}", code):
            sec.bump_fail(request, "bind")
            messages.error(request, "验证码错误或已过期")
            return redirect("bind_email")
        try:
            sec.bind_email_to_user(request.user, email)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("bind_email")
        sec.clear_fail(request, "bind")
        request.session.pop("pending_bind_email", None)
        messages.success(request, "邮箱绑定成功")
        return redirect("settings_home")

    messages.error(request, "未知操作")
    return redirect("bind_email")


@require_http_methods(["GET", "POST"])
def forgot_password(request):
    if request.user.is_authenticated:
        return redirect("inbox")

    step = request.session.get("reset_step", "username")
    show_captcha = sec.needs_captcha(request, "reset")
    captcha_q = sec.make_math_captcha(request) if show_captcha and request.method == "GET" else None

    if request.method == "GET":
        return render(
            request,
            "chat/forgot_password.html",
            {
                "step": step,
                "mail_ok": brevo_configured(),
                "show_captcha": show_captcha,
                "captcha_q": captcha_q,
                "support_tg": sec.support_contact(),
                "masked_email": request.session.get("reset_masked_email", ""),
            },
        )

    action = (request.POST.get("action") or "check").strip()

    if action == "restart":
        for key in ("reset_step", "reset_user_id", "reset_masked_email"):
            request.session.pop(key, None)
        return redirect("forgot_password")

    if show_captcha:
        if not sec.check_math_captcha(request, request.POST.get("captcha", "")):
            sec.bump_fail(request, "reset")
            messages.error(request, "验证码计算错误")
            return redirect("forgot_password")

    if action == "check":
        username = (request.POST.get("username") or "").strip()
        user = User.objects.filter(username=username).first()
        if not user:
            sec.bump_fail(request, "reset")
            messages.error(request, "账号不存在")
            return redirect("forgot_password")
        profile = sec.get_or_create_profile(user)
        if not profile.has_bound_email:
            messages.error(
                request,
                f"该账号未绑定邮箱，无法自助重置。请联系客服协助 {sec.support_contact()}",
            )
            return redirect("forgot_password")
        if not brevo_configured():
            messages.error(request, "邮件服务暂未开通")
            return redirect("forgot_password")
        target = f"reset:{user.pk}"
        if not sec.send_allowed("reset", target):
            messages.error(request, "发送太频繁，请稍后再试")
            return redirect("forgot_password")
        try:
            code = sec.issue_code("reset", target)
            send_code_email(to_email=profile.bound_email, code=code, purpose="reset")
        except MailNotConfigured:
            messages.error(request, "邮件服务暂未开通")
            return redirect("forgot_password")
        except MailSendError as exc:
            messages.error(request, str(exc))
            return redirect("forgot_password")
        request.session["reset_step"] = "code"
        request.session["reset_user_id"] = user.pk
        email = profile.bound_email
        request.session["reset_masked_email"] = _mask_email(email)
        messages.success(request, "验证码已发送到绑定邮箱")
        return redirect("forgot_password")

    if action == "reset":
        user_id = request.session.get("reset_user_id")
        if not user_id:
            messages.error(request, "请重新开始")
            return redirect("forgot_password")
        code = (request.POST.get("code") or "").strip()
        password1 = request.POST.get("password1") or ""
        password2 = request.POST.get("password2") or ""
        if password1 != password2:
            messages.error(request, "两次密码不一致")
            return redirect("forgot_password")
        if len(password1) < 8:
            messages.error(request, "密码至少 8 位")
            return redirect("forgot_password")
        if not sec.verify_code("reset", f"reset:{user_id}", code):
            sec.bump_fail(request, "reset")
            messages.error(request, "验证码错误或已过期")
            return redirect("forgot_password")
        user = User.objects.filter(pk=user_id).first()
        if not user:
            messages.error(request, "账号不存在")
            return redirect("forgot_password")
        user.set_password(password1)
        user.save(update_fields=["password"])
        sec.flush_user_sessions(user.pk)
        sec.clear_fail(request, "reset")
        for key in ("reset_step", "reset_user_id", "reset_masked_email"):
            request.session.pop(key, None)
        messages.success(request, "密码已重置，请使用新密码登录")
        return redirect("login")

    messages.error(request, "未知操作")
    return redirect("forgot_password")


def _mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    if len(name) <= 2:
        masked = name[:1] + "***"
    else:
        masked = name[:2] + "***"
    return f"{masked}@{domain}"
