"""Testes unitários do worker de fila Redis (sem serviços externos)."""

import asyncio
import json
import re
from collections import deque
from collections.abc import AsyncIterator
from fnmatch import fnmatch
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from app.core.config import settings
from app.modules.whatsapp import queue as whatsapp_queue_module
from app.modules.whatsapp.queue import (
    WHATSAPP_INBOUND_JOB_ALIASES,
    WHATSAPP_INBOUND_JOB_TYPE,
    build_inbound_job_id,
)
from app.workers import queue as queue_module
from app.workers.queue import (
    QueueJob,
    QueueJobStatus,
    QueueLimitExceededError,
    dead_letter_key,
    enqueue_job,
    process_next,
    queue_dedupe_key,
    queue_key,
    queue_lock_key,
    run_forever,
    run_once,
)

pytestmark = [pytest.mark.security]


class _FakeRedis:
    """Redis em memória cobrindo listas, locks, dedupe e SCAN."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.lists: dict[str, deque[str]] = {}
        self.set_calls: list[tuple[str, str, int | None]] = []
        self.closed = False

    async def set(
        self,
        key: str,
        value: str,
        *,
        nx: bool = False,
        ex: int | None = None,
    ) -> bool | None:
        self.set_calls.append((key, value, ex))
        if nx and (key in self.values or key in self.lists):
            return None
        self.values[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def eval(
        self,
        script: str,
        numkeys: int,
        *keys_and_args: str,
    ) -> int:
        del numkeys
        if "LLEN" in script:
            key, raw, limit_raw = keys_and_args
            bucket = self.lists.setdefault(key, deque())
            if len(bucket) >= int(limit_raw):
                return 0
            bucket.appendleft(raw)
            return 1
        key, token = keys_and_args
        if self.values.get(key) == token:
            del self.values[key]
            self.ttls.pop(key, None)
            return 1
        return 0

    async def lpush(self, key: str, value: str) -> int:
        bucket = self.lists.setdefault(key, deque())
        bucket.appendleft(value)
        return len(bucket)

    async def rpush(self, key: str, value: str) -> int:
        bucket = self.lists.setdefault(key, deque())
        bucket.append(value)
        return len(bucket)

    async def rpop(self, key: str) -> str | None:
        bucket = self.lists.get(key)
        if not bucket:
            return None
        value = bucket.pop()
        if not bucket:
            del self.lists[key]
        return value

    async def expire(self, key: str, ttl: int) -> bool:
        if key not in self.values and key not in self.lists:
            return False
        self.ttls[key] = ttl
        return True

    async def delete(self, key: str) -> int:
        removed = 0
        if key in self.values:
            del self.values[key]
            self.ttls.pop(key, None)
            removed += 1
        if key in self.lists:
            del self.lists[key]
            removed += 1
        return removed

    async def scan_iter(
        self,
        match: str | None = None,
        count: int | None = None,
    ) -> AsyncIterator[str]:
        del count
        keys = sorted({*self.values, *self.lists})
        for key in keys:
            if match is None or fnmatch(key, match):
                yield key

    async def aclose(self) -> None:
        self.closed = True
        return None


class _FakeSession:
    def __init__(self) -> None:
        self.settings: dict[str, str] = {}
        self.commits = 0
        self.rollbacks = 0

    async def execute(
        self,
        statement: object,
        params: dict[str, object] | None = None,
    ) -> None:
        del statement
        if params and "setting" in params and "tenant_id" in params:
            self.settings[str(params["setting"])] = str(params["tenant_id"])

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


class _FakeSessionContext:
    def __init__(self, session: _FakeSession) -> None:
        self.session = session

    async def __aenter__(self) -> _FakeSession:
        return self.session

    async def __aexit__(self, *args: object) -> None:
        del args
        return None


class _FakeSessionFactory:
    def __init__(self) -> None:
        self.sessions: list[_FakeSession] = []

    def __call__(self) -> _FakeSessionContext:
        session = _FakeSession()
        self.sessions.append(session)
        return _FakeSessionContext(session)


def _envelope(
    *,
    job_id: str,
    tenant_id: UUID,
    job_type: str = "noop",
    attempts: int = 0,
    max_attempts: int = 3,
) -> str:
    return queue_module._serialize(
        QueueJob(
            id=job_id,
            tenant_id=tenant_id,
            type=job_type,
            payload={"x": 1},
            attempts=attempts,
            max_attempts=max_attempts,
        )
    )


async def test_enqueue_uses_tenant_prefix_and_dedupes() -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()

    first_id = await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        "noop",
        {"x": 1},
        job_id="job-1",
    )
    second_id = await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        "noop",
        {"x": 2},
        job_id="job-1",
    )

    assert first_id == "job-1"
    assert second_id == "job-1"
    key = queue_key(tenant_id, "default")
    assert key == f"tenant:{tenant_id}:queue:default"
    assert len(redis.lists[key]) == 1
    dedupe = queue_dedupe_key(tenant_id, "default", "job-1")
    assert redis.ttls[dedupe] > 0
    assert all(item.startswith(f"tenant:{tenant_id}:") for item in redis.values)


async def test_enqueue_rejects_when_tenant_queue_is_full_atomically() -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        "noop",
        job_id="job-1",
        max_queue_length=2,
    )
    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        "noop",
        job_id="job-2",
        max_queue_length=2,
    )

    with pytest.raises(QueueLimitExceededError):
        await enqueue_job(
            redis,  # type: ignore[arg-type]
            tenant_id,
            "noop",
            job_id="job-3",
            max_queue_length=2,
        )

    key = queue_key(tenant_id, "default")
    assert len(redis.lists[key]) == 2
    # Dedupe do job rejeitado é removido para permitir retry posterior.
    assert (
        queue_dedupe_key(tenant_id, "default", "job-3")
        not in redis.values
    )


async def test_process_next_sets_rls_tenant_and_releases_lock() -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()
    seen: list[tuple[UUID, object]] = []

    async def handler(session: object, job: QueueJob) -> object:
        seen.append((job.tenant_id, session))
        return {"ok": True}

    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        "custom",
        job_id="job-ok",
    )
    result = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
        handlers={"custom": handler},  # type: ignore[arg-type]
        lock_ttl_seconds=77,
    )

    assert result is not None
    assert result.status is QueueJobStatus.SUCCEEDED
    assert result.job_id == "job-ok"
    assert len(seen) == 1
    session = factory.sessions[0]
    assert session.settings["app.current_tenant_id"] == str(tenant_id)
    assert session.commits == 1
    assert session.rollbacks == 0
    lock_key = queue_lock_key(tenant_id, "default", "job-ok")
    assert lock_key not in redis.values
    assert any(
        key == lock_key and ttl == 77 for key, _, ttl in redis.set_calls
    )
    assert queue_key(tenant_id, "default") not in redis.lists
    assert all(item.startswith(f"tenant:{tenant_id}:") for item in redis.values)


async def test_tenant_mismatch_is_blocked_and_dead_lettered() -> None:
    redis = _FakeRedis()
    tenant_a = uuid4()
    tenant_b = uuid4()
    factory = _FakeSessionFactory()
    called = False

    async def handler(session: object, job: QueueJob) -> object:
        nonlocal called
        del session, job
        called = True
        return None

    raw = _envelope(job_id="evil", tenant_id=tenant_b)
    await redis.lpush(queue_key(tenant_a, "default"), raw)

    result = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
        handlers={"noop": handler},  # type: ignore[arg-type]
    )

    assert not called
    assert result is not None
    assert result.status is QueueJobStatus.FAILED
    assert result.error == "Tenant do job diverge da fila"
    assert factory.sessions == []
    dead = dead_letter_key(tenant_a, "default")
    entries = list(redis.lists[dead])
    assert len(entries) == 1
    stored = entries[0]
    assert stored != raw
    assert str(tenant_b) not in stored
    assert "evil" not in stored
    envelope = json.loads(stored)
    assert envelope["tenant_id"] == str(tenant_a)
    assert envelope["type"] == "invalid"
    assert envelope["payload"] == {}
    assert envelope["error"] == "tenant_mismatch"
    assert redis.ttls[dead] == settings.queue_dead_letter_ttl_seconds
    assert queue_key(tenant_a, "default") not in redis.lists
    assert dead.startswith(f"tenant:{tenant_a}:")


async def test_handler_failure_retries_and_dead_letters_without_lock_leak() -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()

    async def broken(session: object, job: QueueJob) -> object:
        del session, job
        raise RuntimeError("falhou")

    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        "broken",
        job_id="job-fail",
        max_attempts=2,
    )

    first = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
        handlers={"broken": broken},  # type: ignore[arg-type]
    )
    assert first is not None
    assert first.status is QueueJobStatus.FAILED
    assert first.error is not None
    assert "RuntimeError" in first.error
    assert factory.sessions[0].rollbacks == 1
    assert queue_lock_key(tenant_id, "default", "job-fail") not in redis.values
    assert len(redis.lists[queue_key(tenant_id, "default")]) == 1
    assert dead_letter_key(tenant_id, "default") not in redis.lists

    second = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
        handlers={"broken": broken},  # type: ignore[arg-type]
    )
    assert second is not None
    assert second.status is QueueJobStatus.FAILED
    assert dead_letter_key(tenant_id, "default") in redis.lists
    assert queue_key(tenant_id, "default") not in redis.lists
    assert queue_lock_key(tenant_id, "default", "job-fail") not in redis.values

    third = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
        handlers={"broken": broken},  # type: ignore[arg-type]
    )
    assert third is None


async def test_unknown_job_type_goes_to_dead_letter() -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()
    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        "desconhecido",
        job_id="job-unknown",
    )

    result = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
    )

    assert result is not None
    assert result.status is QueueJobStatus.FAILED
    assert result.error == "Tipo de job desconhecido"
    assert factory.sessions == []
    assert dead_letter_key(tenant_id, "default") in redis.lists


async def test_busy_lock_requeues_and_skips() -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()
    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        "noop",
        job_id="job-busy",
    )
    lock_key = queue_lock_key(tenant_id, "default", "job-busy")
    await redis.set(lock_key, "outro-worker", nx=True, ex=30)

    result = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
    )

    assert result is not None
    assert result.status is QueueJobStatus.SKIPPED
    assert factory.sessions == []
    assert len(redis.lists[queue_key(tenant_id, "default")]) == 1
    assert redis.values[lock_key] == "outro-worker"


async def test_run_once_processes_batch_and_stops() -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()
    for index in range(3):
        await enqueue_job(
            redis,  # type: ignore[arg-type]
            tenant_id,
            "noop",
            job_id=f"job-{index}",
        )

    first = await run_once(
        redis=redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
        max_jobs=2,
    )
    assert first.processed == 2
    assert first.succeeded == 2
    assert first.failed == 0
    assert first.skipped == 0
    assert len(first.jobs) == 2

    second = await run_once(
        redis=redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
        max_jobs=5,
    )
    assert second.processed == 1
    assert second.succeeded == 1

    empty = await run_once(
        redis=redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
    )
    assert empty.processed == 0


async def test_run_forever_exits_gracefully_after_stop() -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()
    stop = asyncio.Event()

    async def handler(session: object, job: QueueJob) -> object:
        del session, job
        stop.set()
        return None

    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        "custom",
        job_id="job-stop",
    )
    summary = await run_forever(
        redis=redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
        handlers={"custom": handler},  # type: ignore[arg-type]
        poll_interval_seconds=60,
        stop_event=stop,
    )

    assert summary.processed == 1
    assert summary.succeeded == 1
    assert summary.failed == 0
    assert queue_key(tenant_id, "default") not in redis.lists


def test_invalid_queue_name_is_rejected() -> None:
    with pytest.raises(ValueError, match="Nome de fila"):
        queue_key(uuid4(), "fila:com:dois-pontos")
    with pytest.raises(ValueError, match="Nome de fila"):
        queue_key(uuid4(), "fila\n")


async def test_invalid_job_identifiers_are_rejected() -> None:
    redis = _FakeRedis()
    with pytest.raises(ValueError, match="Tipo de job"):
        await enqueue_job(
            redis,  # type: ignore[arg-type]
            uuid4(),
            "tipo com espaço",
        )
    with pytest.raises(ValueError, match="Job id"):
        await enqueue_job(
            redis,  # type: ignore[arg-type]
            uuid4(),
            "noop",
            job_id="job\nmalicioso",
        )


def test_whatsapp_inbound_job_id_is_stable_unique_and_valid() -> None:
    pattern = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
    first = build_inbound_job_id("123456", "wamid.abc")
    second = build_inbound_job_id("123456", "wamid.abc")
    other = build_inbound_job_id("123456", "wamid.outro")
    assert first == second
    assert first != other
    assert pattern.fullmatch(first)

    fallback_a = build_inbound_job_id("123456", None)
    fallback_b = build_inbound_job_id("123456", None)
    assert fallback_a != fallback_b
    assert pattern.fullmatch(fallback_a)
    assert pattern.fullmatch(fallback_b)


async def test_whatsapp_inbound_handler_uses_own_redis_and_delivers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()
    urls: list[str] = []
    calls: list[dict[str, object]] = []

    def fake_create_redis(url: str) -> _FakeRedis:
        urls.append(url)
        return redis

    async def fake_handle(
        session: object,
        redis_client: object,
        **kwargs: object,
    ) -> object:
        calls.append({"session": session, "redis": redis_client, **kwargs})
        return SimpleNamespace(
            conversation_id=uuid4(),
            intent="booking",
        )

    monkeypatch.setattr(
        whatsapp_queue_module,
        "create_redis",
        fake_create_redis,
    )
    monkeypatch.setattr(
        whatsapp_queue_module,
        "handle_tenant_message",
        fake_handle,
    )
    job_id = build_inbound_job_id("123456", "wamid.ok")
    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        WHATSAPP_INBOUND_JOB_TYPE,
        {
            "phone": "5511999999999",
            "text": "Oi",
            "external_id": "wamid.ok",
            "phone_number_id": "123456",
        },
        job_id=job_id,
    )

    result = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
    )

    assert result is not None
    assert result.status is QueueJobStatus.SUCCEEDED
    assert urls == [settings.redis_url]
    assert len(calls) == 1
    call = calls[0]
    assert call["session"] is factory.sessions[0]
    assert call["redis"] is redis
    assert call["tenant_id"] == tenant_id
    assert call["phone"] == "5511999999999"
    assert call["text"] == "Oi"
    assert call["external_id"] == "wamid.ok"
    assert call["deliver"] is True
    assert redis.closed is True
    assert factory.sessions[0].commits == 1
    assert queue_lock_key(tenant_id, "default", job_id) not in redis.values


async def test_whatsapp_inbound_handler_rejects_invalid_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()

    def fail_create_redis(url: str) -> object:
        raise AssertionError(f"Redis não deveria ser criado: {url}")

    monkeypatch.setattr(
        whatsapp_queue_module,
        "create_redis",
        fail_create_redis,
    )
    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        WHATSAPP_INBOUND_JOB_TYPE,
        {"phone": "5511999999999"},
        job_id="wa-invalido",
    )

    result = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
    )

    assert result is not None
    assert result.status is QueueJobStatus.FAILED
    assert result.error is not None
    assert "Payload de WhatsApp inválido" in result.error
    assert factory.sessions[0].rollbacks == 1
    assert len(redis.lists[queue_key(tenant_id, "default")]) == 1


async def test_whatsapp_inbound_handler_error_propagates_and_closes_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()

    async def broken_handle(
        session: object,
        redis_client: object,
        **kwargs: object,
    ) -> object:
        del session, redis_client, kwargs
        raise RuntimeError("falha simulada no processamento")

    monkeypatch.setattr(
        whatsapp_queue_module,
        "create_redis",
        lambda url: redis,
    )
    monkeypatch.setattr(
        whatsapp_queue_module,
        "handle_tenant_message",
        broken_handle,
    )
    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        WHATSAPP_INBOUND_JOB_TYPE,
        {
            "phone": "5511999999999",
            "text": "Oi",
            "external_id": "wamid.falha",
            "phone_number_id": "123456",
        },
        job_id="wa-falha",
    )

    result = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
    )

    assert result is not None
    assert result.status is QueueJobStatus.FAILED
    assert result.error is not None
    assert "RuntimeError" in result.error
    assert redis.closed is True
    assert queue_lock_key(tenant_id, "default", "wa-falha") not in redis.values
    assert len(redis.lists[queue_key(tenant_id, "default")]) == 1


@pytest.mark.parametrize("job_type", WHATSAPP_INBOUND_JOB_ALIASES)
async def test_whatsapp_dead_letter_redacts_pii_and_applies_ttl(
    monkeypatch: pytest.MonkeyPatch,
    job_type: str,
) -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()
    phone = "5511987654321"
    text = "mensagem confidencial de teste"

    async def broken_handle(
        session: object,
        redis_client: object,
        **kwargs: object,
    ) -> object:
        del session, redis_client, kwargs
        raise RuntimeError("falha simulada")

    def fake_create_redis(url: str) -> _FakeRedis:
        del url
        return redis

    monkeypatch.setattr(
        whatsapp_queue_module,
        "create_redis",
        fake_create_redis,
    )
    monkeypatch.setattr(
        whatsapp_queue_module,
        "handle_tenant_message",
        broken_handle,
    )
    monkeypatch.setattr(settings, "queue_dead_letter_ttl_seconds", 1234)
    job_id = build_inbound_job_id("123456", "wamid.pii")
    await enqueue_job(
        redis,  # type: ignore[arg-type]
        tenant_id,
        job_type,
        {
            "phone": phone,
            "text": text,
            "external_id": "wamid.pii",
            "phone_number_id": "123456",
            "extra": "conteudo-nao-exposto",
        },
        job_id=job_id,
        max_attempts=1,
    )

    result = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
    )

    assert result is not None
    assert result.status is QueueJobStatus.FAILED
    assert queue_lock_key(tenant_id, "default", job_id) not in redis.values
    dead = dead_letter_key(tenant_id, "default")
    entries = list(redis.lists[dead])
    assert len(entries) == 1
    stored = entries[0]
    assert phone not in stored
    assert text not in stored
    assert "conteudo-nao-exposto" not in stored
    envelope = json.loads(stored)
    assert envelope["id"] == job_id
    assert envelope["tenant_id"] == str(tenant_id)
    assert envelope["type"] == job_type
    assert "attempts" in envelope
    assert envelope["max_attempts"] == 1
    assert envelope["payload"] == {
        "external_id": "wamid.pii",
        "phone_number_id": "123456",
        "phone": "[redacted]",
        "text": "[redacted]",
    }
    assert redis.ttls[dead] == 1234


@pytest.mark.parametrize("raw_kind", ["invalid_json", "missing_type"])
async def test_invalid_envelope_dead_letter_discards_raw_sensitive_content(
    raw_kind: str,
) -> None:
    redis = _FakeRedis()
    tenant_id = uuid4()
    factory = _FakeSessionFactory()
    phone = "5511911112222"
    text = "conteudo sensivel"
    if raw_kind == "invalid_json":
        raw = f'{{"phone":"{phone}","text":"{text}"'
    else:
        raw = json.dumps(
            {
                "id": "job-invalido",
                "tenant_id": str(tenant_id),
                "payload": {"phone": phone, "text": text},
            }
        )
    await redis.lpush(queue_key(tenant_id, "default"), raw)

    result = await process_next(
        redis,  # type: ignore[arg-type]
        session_factory=factory,  # type: ignore[arg-type]
    )

    assert result is not None
    assert result.status is QueueJobStatus.FAILED
    assert result.error == "Envelope de job inválido"
    assert factory.sessions == []
    dead = dead_letter_key(tenant_id, "default")
    entries = list(redis.lists[dead])
    assert len(entries) == 1
    stored = entries[0]
    assert phone not in stored
    assert text not in stored
    assert raw not in stored
    envelope = json.loads(stored)
    assert envelope["tenant_id"] == str(tenant_id)
    assert envelope["type"] == "invalid"
    assert envelope["payload"] == {}
    assert envelope["error"] == "invalid_envelope"
    assert redis.ttls[dead] == settings.queue_dead_letter_ttl_seconds
