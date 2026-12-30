"""Regressões do Agente 7: fila/rate limit, Meta limitada e auditoria workers."""

from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from app.core.whatsapp import WhatsAppCredentials
from app.integrations import meta_whatsapp
from app.modules.whatsapp import service as whatsapp_service
from app.modules.whatsapp.queue import allow_whatsapp_inbound_message
from app.workers import automations as automations_worker
from app.workers import birthday_credits as birthday_worker

pytestmark = [pytest.mark.security]


class _RateRedis:
    def __init__(self) -> None:
        self.counters: dict[str, int] = {}
        self.ttls: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    async def expire(self, key: str, ttl: int) -> bool:
        if key not in self.counters:
            return False
        self.ttls[key] = ttl
        return True


async def test_whatsapp_webhook_rate_limit_keys_are_tenant_scoped() -> None:
    redis = _RateRedis()
    tenant_id = uuid4()
    phone = "5511999990001"

    assert await allow_whatsapp_inbound_message(
        redis,  # type: ignore[arg-type]
        tenant_id=tenant_id,
        phone=phone,
        max_per_phone=2,
        max_per_tenant=5,
    )
    assert await allow_whatsapp_inbound_message(
        redis,  # type: ignore[arg-type]
        tenant_id=tenant_id,
        phone=phone,
        max_per_phone=2,
        max_per_tenant=5,
    )
    assert not await allow_whatsapp_inbound_message(
        redis,  # type: ignore[arg-type]
        tenant_id=tenant_id,
        phone=phone,
        max_per_phone=2,
        max_per_tenant=5,
    )
    assert all(
        key.startswith(f"tenant:{tenant_id}:") for key in redis.counters
    )
    assert all(phone not in key for key in redis.counters)
    assert all(ttl > 0 for ttl in redis.ttls.values())


async def test_whatsapp_webhook_rate_limit_enforces_tenant_cap() -> None:
    redis = _RateRedis()
    tenant_id = uuid4()
    for index in range(2):
        assert await allow_whatsapp_inbound_message(
            redis,  # type: ignore[arg-type]
            tenant_id=tenant_id,
            phone=f"55119999910{index:02d}",
            max_per_phone=10,
            max_per_tenant=2,
        )
    assert not await allow_whatsapp_inbound_message(
        redis,  # type: ignore[arg-type]
        tenant_id=tenant_id,
        phone="5511999991099",
        max_per_phone=10,
        max_per_tenant=2,
    )


class _StreamResponse:
    def __init__(
        self,
        chunks: list[bytes],
        *,
        headers: dict[str, str] | None = None,
        status_code: int = 200,
    ) -> None:
        self._chunks = chunks
        self.headers = headers or {}
        self.status_code = status_code
        self.is_success = 200 <= status_code < 300

    async def aiter_bytes(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk


class _StreamContext:
    def __init__(self, response: _StreamResponse) -> None:
        self._response = response

    async def __aenter__(self) -> _StreamResponse:
        return self._response

    async def __aexit__(self, *args: object) -> None:
        del args
        return None


class _StreamClient:
    response: _StreamResponse = _StreamResponse([b"{}"])

    def __init__(self, timeout: float | None = None) -> None:
        self.timeout = timeout

    async def __aenter__(self) -> "_StreamClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        del args
        return None

    def stream(self, method: str, url: str, **kwargs: object) -> _StreamContext:
        del method, url, kwargs
        return _StreamContext(self.response)


async def test_meta_graph_response_is_bounded_by_streaming_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(meta_whatsapp.httpx, "AsyncClient", _StreamClient)
    _StreamClient.response = _StreamResponse(
        [b"a" * (meta_whatsapp._MAX_RESPONSE_BYTES + 1)],
        headers={},
    )
    with pytest.raises(meta_whatsapp.MetaWhatsAppError):
        await meta_whatsapp.fetch_phone_details("123", "token")

    _StreamClient.response = _StreamResponse(
        [b"{}"],
        headers={
            "content-length": str(meta_whatsapp._MAX_RESPONSE_BYTES + 1)
        },
    )
    with pytest.raises(meta_whatsapp.MetaWhatsAppError):
        await meta_whatsapp.fetch_phone_details("123", "token")


def test_cached_whatsapp_credentials_are_invalidated() -> None:
    tenant_id = uuid4()
    credentials = whatsapp_service._TenantWhatsAppCredentials(
        tenant_id=tenant_id,
        phone_number_id="123",
        access_token="token-secreto",
        version=whatsapp_service._current_credential_version(tenant_id),
    )
    assert isinstance(credentials, WhatsAppCredentials)
    assert credentials.access_token == "token-secreto"
    whatsapp_service.invalidate_tenant_credentials(tenant_id)
    assert credentials.access_token == ""


class _FakeEngine:
    def __init__(self, label: str) -> None:
        self.label = label
        self.disposed = False

    async def dispose(self) -> None:
        self.disposed = True


class _FakeMappings:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows

    def __iter__(self) -> Iterator[dict[str, object]]:
        return iter(self._rows)


class _FakeResult:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows

    def mappings(self) -> _FakeMappings:
        return _FakeMappings(self._rows)


class _FakeSession:
    def __init__(self, *, tenants: list[SimpleNamespace]) -> None:
        self._tenants = tenants
        self.rollbacks = 0

    async def execute(self, *args: object, **kwargs: object) -> _FakeResult:
        del args, kwargs
        # `system_active_tenants_for_workers()` retorna (id, slug).
        return _FakeResult(
            [{"id": tenant.id, "slug": tenant.slug} for tenant in self._tenants]
        )

    async def rollback(self) -> None:
        self.rollbacks += 1

    async def scalars(self, query: object) -> SimpleNamespace:
        del query
        return SimpleNamespace(all=lambda: list(self._tenants))


class _FakeSessionContext(AbstractAsyncContextManager[_FakeSession]):
    def __init__(self, session: _FakeSession) -> None:
        self._session = session

    async def __aenter__(self) -> _FakeSession:
        return self._session

    async def __aexit__(self, *args: object) -> None:
        del args
        return None


def _fake_engines(
    tenants: list[SimpleNamespace],
) -> tuple[
    Callable[[str], _FakeEngine],
    Callable[[_FakeEngine], Callable[[], _FakeSessionContext]],
    list[_FakeEngine],
]:
    engines: list[_FakeEngine] = []

    def create_engine(url: str) -> _FakeEngine:
        del url
        engine = _FakeEngine("owner" if len(engines) == 0 else "app")
        engines.append(engine)
        return engine

    def create_session_factory(
        engine: _FakeEngine,
    ) -> Callable[[], _FakeSessionContext]:
        del engine
        return lambda: _FakeSessionContext(_FakeSession(tenants=tenants))

    return create_engine, create_session_factory, engines


async def test_automations_worker_records_system_audit_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = uuid4()
    tenants = [SimpleNamespace(id=tenant_id, slug="clinica-teste")]
    create_engine, create_session_factory, engines = _fake_engines(tenants)
    audits: list[dict[str, object]] = []

    async def fake_set_tenant(session: object, value: UUID) -> None:
        del session, value

    async def fake_list_rules(session: object, *, tenant_id: UUID) -> list[object]:
        del session, tenant_id
        return []

    async def fake_schedule(
        session: object,
        *,
        tenant_id: UUID,
        today: object,
    ) -> None:
        del session, tenant_id, today

    async def fake_run_due(
        session: object,
        *,
        tenant_id: UUID,
    ) -> dict[str, int]:
        del session, tenant_id
        return {"processed": 3, "sent": 2, "failed": 0, "skipped": 1}

    async def fake_record_audit(
        session: object,
        **kwargs: object,
    ) -> None:
        del session
        audits.append(dict(kwargs))

    monkeypatch.setattr(
        automations_worker,
        "create_engine",
        create_engine,
    )
    monkeypatch.setattr(
        automations_worker,
        "create_session_factory",
        create_session_factory,
    )
    monkeypatch.setattr(
        automations_worker,
        "set_tenant_context",
        fake_set_tenant,
    )
    monkeypatch.setattr(automations_worker, "list_rules", fake_list_rules)
    monkeypatch.setattr(
        automations_worker,
        "schedule_winback_runs",
        fake_schedule,
    )
    monkeypatch.setattr(automations_worker, "run_due", fake_run_due)
    monkeypatch.setattr(automations_worker, "record_audit", fake_record_audit)

    result = await automations_worker.run_all()

    assert result.processed == 3
    assert result.sent == 2
    assert len(audits) == 1
    audit = audits[0]
    assert audit["tenant_id"] == tenant_id
    assert audit["actor"] is None
    assert audit["actor_role"] == "SYSTEM"
    assert audit["action"] == "system.automation.run"
    assert audit["resource_type"] == "automation_run"
    assert audit["ip_address"] is None
    assert audit["details"] == {
        "processed": 3,
        "sent": 2,
        "failed": 0,
        "skipped": 1,
        "source": "scheduler",
    }
    assert all(engine.disposed for engine in engines)


async def test_birthday_worker_records_system_audit_log_without_pii(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = uuid4()
    tenants = [SimpleNamespace(id=tenant_id, slug="clinica-aniversario")]
    create_engine, create_session_factory, engines = _fake_engines(tenants)
    audits: list[dict[str, object]] = []

    async def fake_set_tenant(session: object, value: UUID) -> None:
        del session, value

    async def fake_create_credits(
        session: object,
        *,
        tenant_id: UUID,
    ) -> SimpleNamespace:
        del session, tenant_id
        return SimpleNamespace(
            created=2,
            year="2026",
            total_amount=Decimal("40.00"),
        )

    async def fake_record_audit(
        session: object,
        **kwargs: object,
    ) -> None:
        del session
        audits.append(dict(kwargs))

    monkeypatch.setattr(
        birthday_worker,
        "create_engine",
        create_engine,
    )
    monkeypatch.setattr(
        birthday_worker,
        "create_session_factory",
        create_session_factory,
    )
    monkeypatch.setattr(
        birthday_worker,
        "set_tenant_context",
        fake_set_tenant,
    )
    monkeypatch.setattr(
        birthday_worker,
        "create_birthday_credits",
        fake_create_credits,
    )
    monkeypatch.setattr(birthday_worker, "record_audit", fake_record_audit)

    result = await birthday_worker.run_all()

    assert result.created == 2
    assert len(audits) == 1
    audit = audits[0]
    assert audit["tenant_id"] == tenant_id
    assert audit["actor"] is None
    assert audit["actor_role"] == "SYSTEM"
    assert audit["action"] == "system.birthday_credits.run"
    assert audit["resource_type"] == "client_credit"
    assert audit["ip_address"] is None
    assert audit["details"] == {
        "source": "scheduler",
        "year": "2026",
        "created": 2,
        "total_amount": "40.00",
    }
    assert all(engine.disposed for engine in engines)
