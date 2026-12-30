"""Testes do envio de e-mail: TLS verificado, sem vazamento em logs e async."""

import logging
import ssl
import threading
from typing import Any, ClassVar

import pytest
from app.core import email as email_module
from app.core.config import settings
from app.core.email import send_email, send_email_async


class _FakeSMTP:
    instances: ClassVar[list["_FakeSMTP"]] = []

    def __init__(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.starttls_context: ssl.SSLContext | None = None
        self.login_args: tuple[str, str] | None = None
        self.sent: list[Any] = []
        _FakeSMTP.instances.append(self)

    def __enter__(self) -> "_FakeSMTP":
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def starttls(self, *, context: ssl.SSLContext | None = None) -> None:
        self.starttls_context = context

    def login(self, user: str, password: str) -> None:
        self.login_args = (user, password)

    def send_message(self, message: Any) -> None:
        self.sent.append(message)


@pytest.fixture(autouse=True)
def _clear_instances() -> None:
    _FakeSMTP.instances.clear()


def test_mock_fallback_does_not_log_body_token_or_recipient(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "mock")
    monkeypatch.setattr(settings, "smtp_host", "")
    with caplog.at_level(logging.INFO):
        result = send_email(
            to="vitima@example.com",
            subject="Recuperação de senha",
            body="Link: https://app/redefinir?token=TOKEN-SECRETO-123",
        )

    assert result is False
    assert "TOKEN-SECRETO-123" not in caplog.text
    assert "vitima@example.com" not in caplog.text


def test_smtp_starttls_uses_verified_ssl_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "smtp")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_user", "smtp-user")
    monkeypatch.setattr(settings, "smtp_password", "smtp-pass")
    monkeypatch.setattr(settings, "email_from", "noreply@example.com")
    monkeypatch.setattr(email_module.smtplib, "SMTP", _FakeSMTP)

    result = send_email(
        to="destinatario@example.com",
        subject="Convite",
        body="Link com token",
    )

    assert result is True
    instance = _FakeSMTP.instances[-1]
    context = instance.starttls_context
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert instance.login_args == ("smtp-user", "smtp-pass")
    assert len(instance.sent) == 1


def test_smtp_failure_does_not_log_recipient_or_body(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _FailingSMTP(_FakeSMTP):
        def starttls(self, *, context: ssl.SSLContext | None = None) -> None:
            raise ssl.SSLCertVerificationError("certificado inválido")

    monkeypatch.setattr(settings, "email_provider", "smtp")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(email_module.smtplib, "SMTP", _FailingSMTP)

    with caplog.at_level(logging.INFO):
        result = send_email(
            to="vitima@example.com",
            subject="Recuperação",
            body="token=TOKEN-SECRETO-456",
        )

    assert result is False
    assert "vitima@example.com" not in caplog.text
    assert "TOKEN-SECRETO-456" not in caplog.text


async def test_send_email_async_runs_in_worker_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main_thread = threading.get_ident()
    seen: dict[str, int] = {}

    def _fake_send_email(*, to: str, subject: str, body: str) -> bool:
        del to, subject, body
        seen["thread"] = threading.get_ident()
        return True

    monkeypatch.setattr(email_module, "send_email", _fake_send_email)

    assert await send_email_async(to="a@example.com", subject="s", body="b") is True
    assert seen["thread"] != main_thread
