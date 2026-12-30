"""Ponto de entrada da aplicação FastAPI da Major Studio."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.routes.agenda import router as agenda_router
from app.api.routes.ai import router as ai_router
from app.api.routes.auth import router as auth_router
from app.api.routes.automations import router as automations_router
from app.api.routes.catalog import router as catalog_router
from app.api.routes.clients import router as clients_router
from app.api.routes.commissions import router as commissions_router
from app.api.routes.finance import router as finance_router
from app.api.routes.health import router as health_router
from app.api.routes.inventory import router as inventory_router
from app.api.routes.mercadopago import router as mercadopago_router
from app.api.routes.payments import router as payments_router
from app.api.routes.payroll import router as payroll_router
from app.api.routes.public_booking import router as public_booking_router
from app.api.routes.public_pwa import router as public_pwa_router
from app.api.routes.sales import router as sales_router
from app.api.routes.storage import router as storage_router
from app.api.routes.subscriptions import router as subscriptions_router
from app.api.routes.system import router as system_router
from app.api.routes.system_billing import router as system_billing_router
from app.api.routes.system_mercadopago import (
    router as system_mercadopago_router,
)
from app.api.routes.tenants import router as tenants_router
from app.api.routes.users import router as users_router
from app.api.routes.whatsapp import router as whatsapp_router
from app.core.config import (
    settings,
    validate_api_production_step_up_secret,
)
from app.core.logging import configure_logging
from app.core.redis import create_redis

_MULTIPART_OVERHEAD_BYTES = 64 * 1024


async def _send_json_error(send: Send, status_code: int, detail: str) -> None:
    payload = json.dumps({"detail": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode("ascii")),
            ],
        }
    )
    await send(
        {
            "type": "http.response.body",
            "body": payload,
            "more_body": False,
        }
    )


class RequestBodyLimitMiddleware:
    """Limita o corpo HTTP por Content-Length e por bytes realmente lidos.

    Upload de anexos (storage) e transcrição de áudio têm limites próprios
    maiores e são exceções explícitas; todo o restante usa o teto padrão.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def _limit_for_path(self, path: str) -> int:
        default_limit = max(1, int(settings.max_request_body_bytes))
        prefix = settings.api_v1_prefix.rstrip("/")
        upload_prefix = f"{prefix}/storage/upload/"
        if path.startswith(upload_prefix):
            return max(default_limit, int(settings.storage_max_attachment_bytes))
        transcribe_path = f"{prefix}/ai/command/transcribe"
        if path == transcribe_path or path.startswith(f"{transcribe_path}/"):
            return max(
                default_limit,
                int(settings.groq_audio_max_bytes) + _MULTIPART_OVERHEAD_BYTES,
            )
        return default_limit

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        limit = self._limit_for_path(path)
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        declared_length = headers.get("content-length")
        if declared_length is not None:
            try:
                length = int(declared_length)
            except ValueError:
                await _send_json_error(
                    send,
                    400,
                    "Content-Length inválido",
                )
                return
            if length < 0:
                await _send_json_error(
                    send,
                    400,
                    "Content-Length inválido",
                )
                return
            if length > limit:
                await _send_json_error(
                    send,
                    413,
                    "Corpo da requisição muito grande",
                )
                return

        chunks: list[bytes] = []
        total = 0
        while True:
            message: Message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            if not isinstance(chunk, bytes):
                chunk = bytes(chunk)
            total += len(chunk)
            if total > limit:
                await _send_json_error(
                    send,
                    413,
                    "Corpo da requisição muito grande",
                )
                return
            if chunk:
                chunks.append(chunk)
            if not message.get("more_body", False):
                break

        body = b"".join(chunks)
        sent = False

        async def replay_receive() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {
                    "type": "http.request",
                    "body": body,
                    "more_body": False,
                }
            return await receive()

        await self.app(scope, replay_receive, send)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Valida segredos exclusivos da API e gerencia o cliente Redis."""
    # Somente a API recebe SYSTEM_STEP_UP_SECRET; workers/scheduler/migrate
    # não rodam este lifespan e não devem falhar por ausência do segredo.
    validate_api_production_step_up_secret(
        secret=settings.system_step_up_secret,
        app_env=settings.app_env,
    )
    redis = create_redis(settings.redis_url)
    app.state.redis = redis
    try:
        yield
    finally:
        await redis.aclose()


def create_app() -> FastAPI:
    """Cria e configura a instância da aplicação FastAPI."""
    configure_logging()

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.app_debug,
        lifespan=lifespan,
    )
    application.add_middleware(RequestBodyLimitMiddleware)

    # Health check fica na raiz (probes de orquestradores/edge).
    application.include_router(health_router)

    # Rotas de negócio versionadas.
    application.include_router(auth_router, prefix=settings.api_v1_prefix)
    application.include_router(tenants_router, prefix=settings.api_v1_prefix)
    application.include_router(system_router, prefix=settings.api_v1_prefix)
    application.include_router(
        system_billing_router,
        prefix=settings.api_v1_prefix,
    )
    application.include_router(
        system_mercadopago_router,
        prefix=settings.api_v1_prefix,
    )
    application.include_router(users_router, prefix=settings.api_v1_prefix)
    application.include_router(catalog_router, prefix=settings.api_v1_prefix)
    application.include_router(clients_router, prefix=settings.api_v1_prefix)
    application.include_router(commissions_router, prefix=settings.api_v1_prefix)
    application.include_router(mercadopago_router, prefix=settings.api_v1_prefix)
    application.include_router(payments_router, prefix=settings.api_v1_prefix)
    application.include_router(storage_router, prefix=settings.api_v1_prefix)
    application.include_router(finance_router, prefix=settings.api_v1_prefix)
    application.include_router(sales_router, prefix=settings.api_v1_prefix)
    application.include_router(payroll_router, prefix=settings.api_v1_prefix)
    application.include_router(inventory_router, prefix=settings.api_v1_prefix)
    application.include_router(ai_router, prefix=settings.api_v1_prefix)
    application.include_router(whatsapp_router, prefix=settings.api_v1_prefix)
    application.include_router(
        automations_router,
        prefix=settings.api_v1_prefix,
    )
    application.include_router(agenda_router, prefix=settings.api_v1_prefix)
    application.include_router(
        subscriptions_router,
        prefix=settings.api_v1_prefix,
    )
    application.include_router(
        public_booking_router,
        prefix=settings.api_v1_prefix,
    )
    application.include_router(
        public_pwa_router,
        prefix=settings.api_v1_prefix,
    )

    return application


app = create_app()
