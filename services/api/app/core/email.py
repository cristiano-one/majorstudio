"""Envio de e-mail transacional (mock em dev, SMTP em produção)."""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from functools import partial

from app.core.config import settings

logger = logging.getLogger(__name__)

_pending_emails: set[asyncio.Future[bool]] = set()


def send_email(*, to: str, subject: str, body: str) -> bool:
    """Envia e-mail; sem SMTP configurado descarta sem logar conteúdo/PII."""
    if settings.email_provider != "smtp" or not settings.smtp_host:
        logger.warning(
            "E-mail transacional não enviado: EMAIL_PROVIDER/SMTP_HOST "
            "não configurados"
        )
        return False

    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        context = ssl.create_default_context()
        with smtplib.SMTP(
            settings.smtp_host,
            settings.smtp_port,
            timeout=10,
        ) as smtp:
            smtp.starttls(context=context)
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
        return True
    except (OSError, smtplib.SMTPException):
        # Nunca logar destinatário, corpo, link ou credenciais SMTP.
        logger.warning("Falha ao enviar e-mail transacional")
        return False


async def send_email_async(*, to: str, subject: str, body: str) -> bool:
    """Envia e-mail em thread separada, sem bloquear o event loop."""
    return await asyncio.to_thread(
        send_email,
        to=to,
        subject=subject,
        body=body,
    )


def _send_email_logged(*, to: str, subject: str, body: str) -> bool:
    try:
        return send_email(to=to, subject=subject, body=body)
    except Exception:
        logger.warning("Erro inesperado ao enviar e-mail transacional")
        return False


def _finalize_email(future: asyncio.Future[bool]) -> None:
    _pending_emails.discard(future)
    if future.cancelled():
        return
    exception = future.exception()
    if exception is not None:
        logger.warning("Erro inesperado ao enviar e-mail transacional")


def dispatch_email(*, to: str, subject: str, body: str) -> None:
    """Agenda o envio em background sem segurar a resposta HTTP.

    Usado em fluxos não autenticados (recuperação de senha) para que o tempo
    de resposta não dependa da existência do usuário nem do SMTP.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        _send_email_logged(to=to, subject=subject, body=body)
        return
    future = loop.run_in_executor(
        None,
        partial(_send_email_logged, to=to, subject=subject, body=body),
    )
    _pending_emails.add(future)
    future.add_done_callback(_finalize_email)
