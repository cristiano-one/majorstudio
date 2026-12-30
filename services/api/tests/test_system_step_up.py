"""Testes unitários/da CLI do step-up de uso único do console master."""

import base64
import hashlib
import hmac
import json
import os
import stat
import subprocess
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from app.core.config import settings
from app.core.system_step_up import (
    DEFAULT_STEP_UP_TTL_SECONDS,
    STEP_UP_ACTIONS,
    STEP_UP_HEADER,
    InvalidStepUpTokenError,
    StepUpClaims,
    StepUpConfigurationError,
    StepUpTokenExpiredError,
    StepUpTokenMismatchError,
    create_step_up_token,
    nonce_key,
    require_system_step_up,
    verify_step_up_token,
)
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

SECRET = "segredo-step-up-de-teste-com-mais-de-32-caracteres"
TENANT_A = UUID("11111111-1111-4111-8111-111111111111")
TENANT_B = UUID("22222222-2222-4222-8222-222222222222")
REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "infra" / "scripts" / "system-step-up.sh"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _signed_token(secret: str, payload: object) -> str:
    body = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(
        secret.encode("utf-8"),
        body.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{body}.{_b64url(signature)}"


def _payload(
    *,
    action: str = "tenant.profile",
    tenant_id: str | None = None,
    ttl: int = 60,
    now: int = 1_700_000_000,
) -> dict[str, object]:
    return {
        "v": 1,
        "action": action,
        "tenant_id": str(TENANT_A) if tenant_id is None else tenant_id,
        "nonce": "n" * 32,
        "iat": now,
        "exp": now + ttl,
    }


def test_allowed_actions_cover_console_mutations() -> None:
    assert {
        "tenant.profile",
        "tenant.billing",
        "tenant.payment",
        "tenant.block",
        "tenant.unblock",
        "tenant.cancel",
        "tenant.reactivate",
    } == STEP_UP_ACTIONS
    assert STEP_UP_HEADER == "X-System-Step-Up-Token"


def test_create_and_verify_roundtrip() -> None:
    token = create_step_up_token(
        secret=SECRET,
        action="tenant.profile",
        tenant_id=TENANT_A,
        ttl_seconds=60,
        now=1_700_000_000,
    )

    assert len(token) <= 1024
    assert token.count(".") == 1
    claims = verify_step_up_token(
        secret=SECRET,
        token=token,
        action="tenant.profile",
        tenant_id=TENANT_A,
        now=1_700_000_000,
    )
    assert isinstance(claims, StepUpClaims)
    assert claims.version == 1
    assert claims.action == "tenant.profile"
    assert claims.tenant_id == TENANT_A
    assert len(claims.nonce) >= 24
    assert claims.issued_at == 1_700_000_000
    assert claims.expires_at == 1_700_000_060
    assert claims.iat == claims.issued_at
    assert claims.exp == claims.expires_at

    body = token.split(".")[0]
    padded = body + "=" * (-len(body) % 4)
    payload = json.loads(base64.urlsafe_b64decode(padded))
    assert payload["v"] == 1
    assert payload["tenant_id"] == str(TENANT_A)
    assert payload["exp"] - payload["iat"] == 60

    other_token = create_step_up_token(
        secret=SECRET,
        action="tenant.profile",
        tenant_id=TENANT_A,
        now=1_700_000_000,
    )
    assert other_token != token


def test_token_is_bound_to_action_and_tenant() -> None:
    token = create_step_up_token(
        secret=SECRET,
        action="tenant.profile",
        tenant_id=TENANT_A,
        now=1_700_000_000,
    )

    with pytest.raises(StepUpTokenMismatchError):
        verify_step_up_token(
            secret=SECRET,
            token=token,
            action="tenant.billing",
            tenant_id=TENANT_A,
            now=1_700_000_000,
        )
    with pytest.raises(StepUpTokenMismatchError):
        verify_step_up_token(
            secret=SECRET,
            token=token,
            action="tenant.profile",
            tenant_id=TENANT_B,
            now=1_700_000_000,
        )


def test_wrong_secret_and_tampered_token_rejected() -> None:
    token = create_step_up_token(
        secret=SECRET,
        action="tenant.block",
        tenant_id=TENANT_A,
        now=1_700_000_000,
    )
    body, signature = token.split(".")

    cases = [
        token + "x",
        f"{body}x.{signature}",
        f"{body}.{signature}x",
        f"{body}.{body}",
        "sem-ponto",
        "a.b.c",
        "",
        "." + signature,
        body + ".",
        "é." + signature,
        "A" * 1025,
    ]
    for candidate in cases:
        with pytest.raises(InvalidStepUpTokenError):
            verify_step_up_token(
                secret=SECRET,
                token=candidate,
                action="tenant.block",
                tenant_id=TENANT_A,
                now=1_700_000_000,
            )

    with pytest.raises(InvalidStepUpTokenError):
        verify_step_up_token(
            secret="outro-segredo-com-mais-de-32-caracteres-aqui",
            token=token,
            action="tenant.block",
            tenant_id=TENANT_A,
            now=1_700_000_000,
        )


@pytest.mark.parametrize(
    "payload",
    [
        [],
        "texto",
        {"v": 1},
        {**_payload(), "extra": "x"},
        {**_payload(), "v": 2},
        {**_payload(), "v": True},
        {**_payload(), "action": "tenant.desconhecida"},
        {**_payload(), "tenant_id": "nao-uuid"},
        {**_payload(), "tenant_id": "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA"},
        {**_payload(), "nonce": "curto"},
        {**_payload(), "nonce": 123456789012345678901234567890},
        {**_payload(), "iat": "1700000000"},
        {**_payload(), "exp": 1_700_000_000},
        {**_payload(ttl=0)},
        {**_payload(ttl=301)},
    ],
)
def test_invalid_payload_rejected(payload: object) -> None:
    token = _signed_token(SECRET, payload)
    with pytest.raises(InvalidStepUpTokenError):
        verify_step_up_token(
            secret=SECRET,
            token=token,
            action="tenant.profile",
            tenant_id=TENANT_A,
            now=1_700_000_000,
        )


def test_invalid_json_and_non_base64_body_rejected() -> None:
    bad_json_body = _b64url(b"{not-json")
    signature = hmac.new(
        SECRET.encode("utf-8"),
        bad_json_body.encode("ascii"),
        hashlib.sha256,
    ).digest()
    token = f"{bad_json_body}.{_b64url(signature)}"
    with pytest.raises(InvalidStepUpTokenError):
        verify_step_up_token(
            secret=SECRET,
            token=token,
            action="tenant.profile",
            tenant_id=TENANT_A,
            now=1_700_000_000,
        )

    token_non_b64 = "***.***"
    with pytest.raises(InvalidStepUpTokenError):
        verify_step_up_token(
            secret=SECRET,
            token=token_non_b64,
            action="tenant.profile",
            tenant_id=TENANT_A,
            now=1_700_000_000,
        )


def test_expired_token_rejected() -> None:
    token = create_step_up_token(
        secret=SECRET,
        action="tenant.cancel",
        tenant_id=TENANT_A,
        ttl_seconds=30,
        now=1_700_000_000,
    )
    assert (
        verify_step_up_token(
            secret=SECRET,
            token=token,
            action="tenant.cancel",
            tenant_id=TENANT_A,
            now=1_700_000_029,
        ).expires_at
        == 1_700_000_030
    )
    with pytest.raises(StepUpTokenExpiredError):
        verify_step_up_token(
            secret=SECRET,
            token=token,
            action="tenant.cancel",
            tenant_id=TENANT_A,
            now=1_700_000_030,
        )

    max_ttl_token = create_step_up_token(
        secret=SECRET,
        action="tenant.cancel",
        tenant_id=TENANT_A,
        ttl_seconds=300,
        now=1_700_000_000,
    )
    with pytest.raises(InvalidStepUpTokenError):
        verify_step_up_token(
            secret=SECRET,
            token=max_ttl_token,
            action="tenant.cancel",
            tenant_id=TENANT_A,
            now=1_699_999_999,
        )


@pytest.mark.parametrize("ttl", [0, -1, -60, 301, 999, True, 1.5, "60"])
def test_create_rejects_invalid_ttl(ttl: object) -> None:
    with pytest.raises(StepUpConfigurationError):
        create_step_up_token(
            secret=SECRET,
            action="tenant.profile",
            tenant_id=TENANT_A,
            ttl_seconds=ttl,  # type: ignore[arg-type]
            now=1_700_000_000,
        )


def test_create_accepts_boundary_ttls() -> None:
    for ttl in (1, 300):
        token = create_step_up_token(
            secret=SECRET,
            action="tenant.profile",
            tenant_id=TENANT_A,
            ttl_seconds=ttl,
            now=1_700_000_000,
        )
        claims = verify_step_up_token(
            secret=SECRET,
            token=token,
            action="tenant.profile",
            tenant_id=TENANT_A,
            now=1_700_000_000,
        )
        assert claims.expires_at - claims.issued_at == ttl


def test_create_rejects_invalid_inputs() -> None:
    with pytest.raises(StepUpConfigurationError):
        create_step_up_token(
            secret="",
            action="tenant.profile",
            tenant_id=TENANT_A,
        )
    with pytest.raises(StepUpConfigurationError):
        create_step_up_token(
            secret=SECRET,
            action="tenant.unknown",
            tenant_id=TENANT_A,
        )
    with pytest.raises(StepUpConfigurationError):
        create_step_up_token(
            secret=SECRET,
            action="tenant.profile",
            tenant_id="nao-uuid",
        )
    with pytest.raises(ValueError):
        require_system_step_up("tenant.unknown")


class FakeRedis:
    """Redis assíncrono em memória para validar a dependência sem rede."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int | None] = {}

    async def set(
        self,
        key: str,
        value: str,
        *,
        nx: bool = False,
        ex: int | None = None,
    ) -> bool | None:
        if nx and key in self.values:
            return None
        self.values[key] = value
        self.ttls[key] = ex
        return True


class FailingRedis:
    async def set(self, *args: object, **kwargs: object) -> object:
        raise ConnectionError("redis indisponível")


async def test_dependency_consumes_nonce_once_and_rejects_replay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "system_step_up_secret", SECRET)
    dependency = require_system_step_up("tenant.block")
    redis = FakeRedis()
    token = create_step_up_token(
        secret=SECRET,
        action="tenant.block",
        tenant_id=TENANT_A,
        ttl_seconds=45,
    )

    claims = await dependency(
        tenant_id=TENANT_A,
        x_system_step_up_token=token,
        redis=redis,
    )
    assert claims.action == "tenant.block"
    assert claims.tenant_id == TENANT_A
    key = nonce_key(claims.nonce)
    assert key == f"system:step_up:{claims.nonce}"
    assert redis.values == {key: "1"}
    ttl = redis.ttls[key]
    assert ttl is not None
    assert 1 <= ttl <= 45
    assert token not in redis.values.values()
    assert SECRET not in str(redis.values)

    with pytest.raises(HTTPException) as replay:
        await dependency(
            tenant_id=TENANT_A,
            x_system_step_up_token=token,
            redis=redis,
        )
    assert replay.value.status_code == 403
    assert replay.value.detail == "Token de autorização inválido ou expirado"


async def test_dependency_rejects_missing_wrong_and_expired_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "system_step_up_secret", SECRET)
    dependency = require_system_step_up("tenant.profile")
    redis = FakeRedis()

    for token, tenant_id in (
        ("", TENANT_A),
        ("invalido", TENANT_A),
        (
            create_step_up_token(
                secret=SECRET,
                action="tenant.billing",
                tenant_id=TENANT_A,
            ),
            TENANT_A,
        ),
        (
            create_step_up_token(
                secret=SECRET,
                action="tenant.profile",
                tenant_id=TENANT_B,
            ),
            TENANT_A,
        ),
        (
            create_step_up_token(
                secret=SECRET,
                action="tenant.profile",
                tenant_id=TENANT_A,
                ttl_seconds=1,
                now=1_000,
            ),
            TENANT_A,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await dependency(
                tenant_id=tenant_id,
                x_system_step_up_token=token,
                redis=redis,
            )
        assert exc.value.status_code == 403
        assert exc.value.detail == "Token de autorização inválido ou expirado"
        assert SECRET not in str(exc.value.detail)
    assert redis.values == {}


@pytest.mark.parametrize(
    "weak_secret",
    ["", "curto", "CHANGE_ME-" + "x" * 40, "changeme-" + "y" * 40],
)
async def test_dependency_returns_503_when_runtime_secret_is_weak(
    monkeypatch: pytest.MonkeyPatch,
    weak_secret: str,
) -> None:
    monkeypatch.setattr(settings, "system_step_up_secret", weak_secret)
    dependency = require_system_step_up("tenant.profile")
    redis = FakeRedis()
    token = create_step_up_token(
        secret=weak_secret or "segredo-forte-com-mais-de-32-caracteres-ok",
        action="tenant.profile",
        tenant_id=TENANT_A,
    )

    with pytest.raises(HTTPException) as exc:
        await dependency(
            tenant_id=TENANT_A,
            x_system_step_up_token=token,
            redis=redis,
        )
    assert exc.value.status_code == 503
    assert "inválido" not in str(exc.value.detail).lower()
    assert redis.values == {}


async def test_dependency_returns_503_for_default_secret_outside_dev(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import DEFAULT_SYSTEM_STEP_UP_SECRET

    monkeypatch.setattr(
        settings,
        "system_step_up_secret",
        DEFAULT_SYSTEM_STEP_UP_SECRET,
    )
    monkeypatch.setattr(settings, "app_env", "staging")
    dependency = require_system_step_up("tenant.profile")
    redis = FakeRedis()
    token = create_step_up_token(
        secret=DEFAULT_SYSTEM_STEP_UP_SECRET,
        action="tenant.profile",
        tenant_id=TENANT_A,
    )

    with pytest.raises(HTTPException) as exc:
        await dependency(
            tenant_id=TENANT_A,
            x_system_step_up_token=token,
            redis=redis,
        )
    assert exc.value.status_code == 503
    assert redis.values == {}


async def test_dependency_returns_503_when_redis_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "system_step_up_secret", SECRET)
    dependency = require_system_step_up("tenant.profile")
    token = create_step_up_token(
        secret=SECRET,
        action="tenant.profile",
        tenant_id=TENANT_A,
    )
    with pytest.raises(HTTPException) as exc:
        await dependency(
            tenant_id=TENANT_A,
            x_system_step_up_token=token,
            redis=FailingRedis(),
        )
    assert exc.value.status_code == 503


def _write_env_file(tmp_path: Path, secret: str, *, mode: int = 0o600) -> Path:
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"SYSTEM_STEP_UP_SECRET={secret}\n",
        encoding="utf-8",
    )
    env_file.chmod(mode)
    return env_file


def _run_script(
    env_file: Path,
    *args: str,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["MAJOR_ENV_FILE"] = str(env_file)
    return subprocess.run(
        [str(SCRIPT), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_script_generates_valid_token_only_on_stdout(
    tmp_path: Path,
) -> None:
    assert SCRIPT.exists()
    assert SCRIPT.stat().st_mode & stat.S_IXUSR
    env_file = _write_env_file(tmp_path, SECRET)

    result = _run_script(
        env_file,
        "tenant.block",
        str(TENANT_A),
        "90",
    )

    assert result.returncode == 0, result.stderr
    lines = result.stdout.strip().splitlines()
    assert len(lines) == 1
    token = lines[0]
    assert result.stdout.strip() == token
    assert SECRET not in result.stdout
    assert SECRET not in result.stderr
    claims = verify_step_up_token(
        secret=SECRET,
        token=token,
        action="tenant.block",
        tenant_id=TENANT_A,
    )
    assert claims.tenant_id == TENANT_A
    assert claims.expires_at - claims.issued_at == 90
    assert 1 <= claims.expires_at - claims.issued_at <= 300


def test_cli_script_uses_default_ttl_and_help(tmp_path: Path) -> None:
    env_file = _write_env_file(tmp_path, SECRET)
    result = _run_script(env_file, "tenant.profile", str(TENANT_A))
    assert result.returncode == 0, result.stderr
    token = result.stdout.strip()
    claims = verify_step_up_token(
        secret=SECRET,
        token=token,
        action="tenant.profile",
        tenant_id=TENANT_A,
    )
    assert claims.expires_at - claims.issued_at == DEFAULT_STEP_UP_TTL_SECONDS

    help_result = subprocess.run(
        [str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_result.returncode == 0
    assert "tenant.profile" in help_result.stdout
    assert "tenant.reactivate" in help_result.stdout
    assert "X-System-Step-Up-Token" in help_result.stdout
    assert "system-step-up.sh" in help_result.stdout


@pytest.mark.parametrize(
    "args",
    [
        ("tenant.invalid", str(TENANT_A), "60"),
        ("tenant.block", "nao-uuid", "60"),
        ("tenant.block", str(TENANT_A), "0"),
        ("tenant.block", str(TENANT_A), "301"),
        ("tenant.block", str(TENANT_A), "-1"),
        ("tenant.block", str(TENANT_A), "abc"),
        ("tenant.block", str(TENANT_A), "60", "extra"),
        ("tenant.block",),
    ],
)
def test_cli_script_rejects_invalid_arguments(
    tmp_path: Path,
    args: tuple[str, ...],
) -> None:
    env_file = _write_env_file(tmp_path, SECRET)
    result = _run_script(env_file, *args)
    assert result.returncode != 0
    assert result.stdout == ""
    assert SECRET not in result.stdout
    assert SECRET not in result.stderr


@pytest.mark.parametrize("secret", ["", "curto-demais", "CHANGE_ME-" + "x" * 40])
def test_cli_script_rejects_weak_secret_without_leaking_it(
    tmp_path: Path,
    secret: str,
) -> None:
    env_file = _write_env_file(tmp_path, secret)
    result = _run_script(env_file, "tenant.block", str(TENANT_A), "60")
    assert result.returncode != 0
    assert result.stdout == ""
    if secret:
        assert secret not in result.stdout
        assert secret not in result.stderr
    assert "ERRO" in result.stderr


def test_cli_script_requires_env_file(tmp_path: Path) -> None:
    missing = tmp_path / "missing.env"
    result = _run_script(missing, "tenant.block", str(TENANT_A), "60")
    assert result.returncode != 0
    assert result.stdout == ""
    assert "não encontrado" in result.stderr


def test_fastapi_dependency_wires_path_header_and_get_without_step_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.redis import get_redis

    monkeypatch.setattr(settings, "system_step_up_secret", SECRET)
    fake_app = FastAPI()
    dependency = require_system_step_up("tenant.profile")
    redis = FakeRedis()

    async def override_get_redis() -> FakeRedis:
        return redis

    fake_app.dependency_overrides[get_redis] = override_get_redis

    @fake_app.get("/tenants")
    async def get_tenants() -> dict[str, bool]:
        return {"ok": True}

    @fake_app.patch("/tenants/{tenant_id}/profile")
    async def patch_profile(
        tenant_id: UUID,
        _step_up: StepUpClaims = Depends(dependency),
    ) -> dict[str, str]:
        return {"tenant_id": str(tenant_id)}

    url = f"/tenants/{TENANT_A}/profile"
    expected_error = "Token de autorização inválido ou expirado"
    with TestClient(fake_app) as client:
        assert client.get("/tenants").status_code == 200

        missing = client.patch(url)
        assert missing.status_code == 403
        assert missing.json() == {"detail": expected_error}

        wrong_action_token = create_step_up_token(
            secret=SECRET,
            action="tenant.billing",
            tenant_id=TENANT_A,
        )
        wrong_action = client.patch(
            url,
            headers={STEP_UP_HEADER: wrong_action_token},
        )
        assert wrong_action.status_code == 403
        assert wrong_action.json() == {"detail": expected_error}

        wrong_tenant_token = create_step_up_token(
            secret=SECRET,
            action="tenant.profile",
            tenant_id=TENANT_B,
        )
        wrong_tenant = client.patch(
            url,
            headers={STEP_UP_HEADER: wrong_tenant_token},
        )
        assert wrong_tenant.status_code == 403
        assert wrong_tenant.json() == {"detail": expected_error}

        token = create_step_up_token(
            secret=SECRET,
            action="tenant.profile",
            tenant_id=TENANT_A,
        )
        accepted = client.patch(
            url,
            headers={STEP_UP_HEADER: token},
        )
        assert accepted.status_code == 200
        assert accepted.json() == {"tenant_id": str(TENANT_A)}

        replay = client.patch(
            url,
            headers={STEP_UP_HEADER: token},
        )
        assert replay.status_code == 403
        assert replay.json() == {"detail": expected_error}

        assert client.get("/tenants").status_code == 200


def test_integration_helper_generates_unique_tokens() -> None:
    from tests.integration.system_step_up_helpers import (
        system_step_up_header,
        system_step_up_token,
    )

    tenant_id = uuid4()
    first = system_step_up_token("tenant.profile", tenant_id)
    second = system_step_up_token("tenant.profile", tenant_id)
    assert first != second
    header = system_step_up_header("tenant.profile", tenant_id)
    assert set(header) == {STEP_UP_HEADER}
    claims = verify_step_up_token(
        secret=settings.system_step_up_secret,
        token=header[STEP_UP_HEADER],
        action="tenant.profile",
        tenant_id=tenant_id,
    )
    assert claims.action == "tenant.profile"
