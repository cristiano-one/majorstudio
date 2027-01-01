"""Regressões de hardening de CI, imagens e deploy de produção."""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.security

REPO_ROOT = Path(__file__).resolve().parents[3]
PIPELINE = REPO_ROOT / ".github" / "workflows" / "pipeline.yml"
COMPOSE = REPO_ROOT / "infra" / "compose" / "docker-compose.prod.yml"
DEV_COMPOSE = REPO_ROOT / "infra" / "compose" / "docker-compose.dev.yml"
TLS_OVERLAY = REPO_ROOT / "infra" / "compose" / "docker-compose.tls-dns.yml"
ENV_EXAMPLE = REPO_ROOT / "infra" / ".env.prod.example"
DEV_ENV_EXAMPLE = REPO_ROOT / ".env.example"
BOOTSTRAP = REPO_ROOT / "infra" / "scripts" / "bootstrap-server.sh"
DEPLOY = REPO_ROOT / "infra" / "scripts" / "deploy.sh"
STEP_UP_CLI = REPO_ROOT / "infra" / "scripts" / "system-step-up.sh"
HARDENING_DOC = REPO_ROOT / "docs" / "plan" / "hardening-producao.md"


def _preflight_script() -> str:
    data = yaml.safe_load(PIPELINE.read_text(encoding="utf-8"))
    for step in data["jobs"]["preflight"]["steps"]:
        if step.get("id") == "vars":
            return str(step["run"])
    raise AssertionError("step vars não encontrado no workflow")


def _run_preflight(
    tmp_path: Path,
    *,
    event: str,
    ref_type: str,
    ref_name: str,
    compare_status: str = "behind",
    compare_fails: bool = False,
) -> dict[str, str]:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_curl = fake_bin / "curl"
    fake_curl.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "${FAKE_CURL_FAIL:-0}" = "1" ]; then exit 22; fi\n'
        'printf \'%s\' "${FAKE_COMPARE_JSON:-}"\n',
        encoding="utf-8",
    )
    fake_curl.chmod(0o755)
    output = tmp_path / "github-output"
    output.write_text("", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{fake_bin}:{env['PATH']}",
            "GITHUB_REPOSITORY_OWNER": "cristiano-one",
            "GITHUB_API_URL": "https://api.github.com",
            "GITHUB_REPOSITORY": "cristiano-one/majorstudio",
            "GITHUB_EVENT_NAME": event,
            "GITHUB_REF_TYPE": ref_type,
            "GITHUB_REF_NAME": ref_name,
            "GITHUB_SHA": "abcdef1234567890",
            "GITHUB_OUTPUT": str(output),
            "GH_TOKEN": "fake-token",
            "FAKE_CURL_FAIL": "1" if compare_fails else "0",
            "FAKE_COMPARE_JSON": json.dumps({"status": compare_status}),
        }
    )
    result = subprocess.run(
        ["bash", "-c", _preflight_script()],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return dict(
        line.split("=", 1)
        for line in output.read_text(encoding="utf-8").splitlines()
        if "=" in line
    )


@pytest.mark.parametrize(
    ("event", "ref_type", "ref_name", "status", "fails", "expected_tag", "publish"),
    [
        ("push", "branch", "main", "behind", False, "latest", "true"),
        ("push", "branch", "develop", "behind", False, "develop", "true"),
        ("push", "tag", "v1.2.3", "behind", False, "v1.2.3", "true"),
        ("push", "tag", "v1.2.3", "identical", False, "v1.2.3", "true"),
        (
            "push",
            "tag",
            "v1.2.3",
            "ahead",
            False,
            "unpublished-abcdef123456",
            "false",
        ),
        (
            "push",
            "tag",
            "v1.2.3",
            "diverged",
            False,
            "unpublished-abcdef123456",
            "false",
        ),
        (
            "push",
            "tag",
            "v1.2.3",
            "behind",
            True,
            "unpublished-abcdef123456",
            "false",
        ),
        (
            "push",
            "tag",
            "tag-sem-release",
            "behind",
            False,
            "unpublished-abcdef123456",
            "false",
        ),
        (
            "workflow_dispatch",
            "branch",
            "feature/qualquer",
            "behind",
            False,
            "unpublished-abcdef123456",
            "false",
        ),
        ("pull_request", "branch", "main", "behind", False, "unpublished-abcdef123456", "false"),
    ],
)
def test_preflight_publishes_only_trusted_refs_and_tags(
    tmp_path: Path,
    event: str,
    ref_type: str,
    ref_name: str,
    status: str,
    fails: bool,
    expected_tag: str,
    publish: str,
) -> None:
    values = _run_preflight(
        tmp_path,
        event=event,
        ref_type=ref_type,
        ref_name=ref_name,
        compare_status=status,
        compare_fails=fails,
    )

    assert values["tag"] == expected_tag
    assert values["publish_images"] == publish


def test_production_images_require_immutable_tag_and_digests() -> None:
    compose_text = COMPOSE.read_text(encoding="utf-8")
    assert "IMAGE_TAG:-latest" not in compose_text
    assert compose_text.count("IMAGE_TAG:?") >= 4

    data = yaml.safe_load(compose_text)
    services = data["services"]
    for name in ("api", "web", "worker", "scheduler"):
        image = str(services[name]["image"])
        assert "${IMAGE_TAG:?" in image, (name, image)
    for name in ("traefik", "postgres", "redis", "seaweedfs"):
        image = str(services[name]["image"])
        assert "@sha256:" in image, (name, image)

    assert "IMAGE_TAG=latest" not in ENV_EXAMPLE.read_text(encoding="utf-8")
    assert not re.search(
        r"^IMAGE_TAG=latest\s*$",
        BOOTSTRAP.read_text(encoding="utf-8"),
        re.MULTILINE,
    )

    stage_names = {"base", "builder", "build-artifacts", "deps", "prod-deps"}
    for dockerfile in (
        REPO_ROOT / "services/api/Dockerfile",
        REPO_ROOT / "apps/web/Dockerfile",
    ):
        for line in dockerfile.read_text(encoding="utf-8").splitlines():
            if not line.startswith("FROM "):
                continue
            image = line.split()[1]
            if image in stage_names:
                continue
            assert "@sha256:" in image, (dockerfile, image)


def test_traefik_static_config_uses_env_vars_so_acme_resolvers_exist() -> None:
    """Traefik ignora env vars se houver arquivo estático; `le`/`ledns` devem existir."""
    data = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    traefik = data["services"]["traefik"]
    volumes = [str(item) for item in traefik.get("volumes", [])]
    assert not any("traefik.yml" in item for item in volumes), volumes

    env = traefik["environment"]
    for key in (
        "TRAEFIK_ENTRYPOINTS_WEB_ADDRESS",
        "TRAEFIK_ENTRYPOINTS_WEBSECURE_ADDRESS",
        "TRAEFIK_PROVIDERS_DOCKER_EXPOSEDBYDEFAULT",
        "TRAEFIK_PROVIDERS_FILE_FILENAME",
        "TRAEFIK_TLS_OPTIONS_DEFAULT_MINVERSION",
        "TRAEFIK_CERTIFICATESRESOLVERS_LE_ACME_EMAIL",
        "TRAEFIK_CERTIFICATESRESOLVERS_LE_ACME_STORAGE",
        "TRAEFIK_CERTIFICATESRESOLVERS_LE_ACME_HTTPCHALLENGE",
        "TRAEFIK_CERTIFICATESRESOLVERS_LE_ACME_HTTPCHALLENGE_ENTRYPOINT",
    ):
        assert key in env, key
    # healthcheck `traefik healthcheck --ping` consulta o ping na porta padrão 8080
    assert env["TRAEFIK_ENTRYPOINTS_TRAEFIK_ADDRESS"] == ":8080"

    overlay = yaml.safe_load(TLS_OVERLAY.read_text(encoding="utf-8"))
    overlay_env = overlay["services"]["traefik"]["environment"]
    for key in (
        "CF_DNS_API_TOKEN",
        "TRAEFIK_CERTIFICATESRESOLVERS_LEDNS_ACME_EMAIL",
        "TRAEFIK_CERTIFICATESRESOLVERS_LEDNS_ACME_DNSCHALLENGE_PROVIDER",
    ):
        assert key in overlay_env, key


def test_traefik_image_negotiates_docker_api_version() -> None:
    """Docker Engine 29+ exige API >= 1.40; Traefik só negocia a partir da v3.6.1."""
    for compose in (COMPOSE, DEV_COMPOSE):
        services = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]
        image = str(services["traefik"]["image"]).split("@", 1)[0]
        match = re.fullmatch(r"traefik:v(\d+)\.(\d+)\.(\d+)", image)
        assert match, image
        version = tuple(int(part) for part in match.groups())
        assert version >= (3, 6, 1), (compose.name, image)


def test_deploy_rejects_missing_or_latest_image_tag(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("APP_ENV=production\n", encoding="utf-8")
    env_file.chmod(0o600)
    base_env = os.environ.copy()
    base_env["MAJOR_ENV_FILE"] = str(env_file)
    base_env.pop("IMAGE_TAG", None)

    missing = subprocess.run(
        ["bash", str(DEPLOY)],
        cwd=REPO_ROOT,
        env=base_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing.returncode != 0
    assert "IMAGE_TAG" in missing.stderr

    latest_env = base_env | {"IMAGE_TAG": "latest"}
    latest = subprocess.run(
        ["bash", str(DEPLOY)],
        cwd=REPO_ROOT,
        env=latest_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert latest.returncode != 0
    assert "latest" in latest.stderr


def test_bootstrap_unquoted_heredocs_do_not_contain_backticks() -> None:
    """Backticks em heredoc sem aspas viram command substitution no bash."""
    in_unquoted_heredoc = False
    for lineno, line in enumerate(
        BOOTSTRAP.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not in_unquoted_heredoc:
            if line.rstrip().endswith("<<EOF"):
                in_unquoted_heredoc = True
            continue
        if line == "EOF":
            in_unquoted_heredoc = False
            continue
        assert "`" not in line, (
            f"backtick em heredoc não citado em bootstrap-server.sh:{lineno} "
            "será executado como comando"
        )
    assert not in_unquoted_heredoc


def test_zero_leak_security_gate_fails_when_no_tests_collected() -> None:
    text = PIPELINE.read_text(encoding="utf-8")
    assert "|| [ $? -eq 5 ]" not in text
    assert "uv run pytest -q -m security" in text


def test_ci_actions_pinned_to_full_sha_and_toolchains_exact() -> None:
    text = PIPELINE.read_text(encoding="utf-8")
    data = yaml.safe_load(text)

    uses: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "uses" and isinstance(value, str):
                    uses.append(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    assert uses
    for use in uses:
        assert re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", use), use

    # Toolchain exata e verificada por hash (sem pip install uv/floating).
    assert "pip install uv" not in text
    assert "UV_VERSION=\"0.13.13\"" in text
    assert "282acd989aab172885143c209d8ecf3b5cce1d38a8756f243567853039f26dde" in text
    assert "sha256sum -c -" in text
    # `uv --version` inclui metadados (commit/data/arch); comparar só o prefixo.
    assert '[ "$installed" = "uv $UV_VERSION" ]' not in text
    assert 'case "$installed" in' in text
    for job, expected in (("test-web", "9.15.9"), ("test-mobile", "12.28.0")):
        steps = data["jobs"][job]["steps"]
        pnpm_steps = [s for s in steps if str(s.get("uses", "")).startswith("pnpm/action-setup@")]
        assert len(pnpm_steps) == 1
        assert str(pnpm_steps[0]["with"]["version"]) == expected

    # Lockfiles congelados sem fallback que regenere dependências.
    assert "uv lock --check" in text
    assert "uv sync --frozen --all-extras --dev" in text
    assert "uv pip install" not in text
    assert "|| pnpm install" not in text
    assert "|| uv" not in text
    assert text.count("pnpm install --frozen-lockfile") == 2

    # Imagens de serviço do CI também fixadas por digest.
    services = data["jobs"]["test-api"]["services"]
    for name in ("postgres", "redis"):
        assert "@sha256:" in str(services[name]["image"]), name

    # packages:write somente nos jobs de build.
    assert "packages" not in str(data.get("permissions", {}))
    jobs_with_packages = {
        name
        for name, job in data["jobs"].items()
        if "packages" in (job.get("permissions") or {})
    }
    assert jobs_with_packages == {"build-api", "build-web"}


def test_prod_compose_has_no_insecure_defaults_and_isolates_owner_credentials() -> None:
    raw = COMPOSE.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    services = data["services"]

    assert "PAYMENT_PROVIDER:-mock" not in raw
    assert "PAYMENT_PROVIDER: ${PAYMENT_PROVIDER:?" in raw

    # Senha do app obrigatória, distinta e sem fallback para POSTGRES_PASSWORD.
    assert "POSTGRES_APP_PASSWORD:-" not in raw
    assert "POSTGRES_APP_PASSWORD: ${POSTGRES_APP_PASSWORD:?" in raw
    assert "POSTGRES_APP_PASSWORD: ${POSTGRES_PASSWORD}" not in raw
    postgres_env = services["postgres"]["environment"]
    assert "POSTGRES_APP_PASSWORD" in postgres_env
    assert "POSTGRES_SYSTEM_PASSWORD" not in postgres_env
    assert "POSTGRES_SYSTEM_PASSWORD" not in raw
    assert "SYSTEM_DATABASE_URL" not in raw

    # Runtime (api/worker/scheduler) recebe apenas DATABASE_URL (major_app);
    # nunca owner/DDL, SYSTEM_DATABASE_URL ou credenciais do banco.
    api_env_anchor = data["x-api-env"]
    assert "SYSTEM_STEP_UP_SECRET" not in api_env_anchor
    for name in ("api", "worker", "scheduler"):
        env = services[name]["environment"]
        for forbidden in (
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
            "POSTGRES_APP_PASSWORD",
            "POSTGRES_SYSTEM_PASSWORD",
            "MIGRATION_DATABASE_URL",
            "SYSTEM_DATABASE_URL",
        ):
            assert forbidden not in env, (name, forbidden)
        assert "${DATABASE_URL:?" in str(env["DATABASE_URL"])
        assert str(env["PAYMENT_PROVIDER"]).startswith("${PAYMENT_PROVIDER:?")
        if name == "api":
            assert "${SYSTEM_STEP_UP_SECRET:?" in str(env["SYSTEM_STEP_UP_SECRET"])
        else:
            assert "SYSTEM_STEP_UP_SECRET" not in env, name

    migrate_env = services["migrate"]["environment"]
    assert "migrations" in services["migrate"]["profiles"]
    assert "${MIGRATION_DATABASE_URL:?" in str(migrate_env["MIGRATION_DATABASE_URL"])
    assert "${POSTGRES_APP_USER:-major_app}" in str(
        migrate_env["POSTGRES_APP_USER"]
    )
    assert "${POSTGRES_SYSTEM_USER:-major_system}" in str(
        migrate_env["POSTGRES_SYSTEM_USER"]
    )
    assert "SYSTEM_STEP_UP_SECRET" not in migrate_env

    # Traefik: limite de body no edge + rota de upload com teto maior.
    api_labels = services["api"]["labels"]
    assert "api-body-limit@file" in api_labels["traefik.http.routers.major-api.middlewares"]
    assert (
        "api-upload-body-limit@file"
        in api_labels["traefik.http.routers.major-api-upload.middlewares"]
    )
    assert int(api_labels["traefik.http.routers.major-api-upload.priority"]) > int(
        api_labels["traefik.http.routers.major-api.priority"]
    )
    dynamic = yaml.safe_load((REPO_ROOT / "infra" / "traefik" / "dynamic.yml").read_text())
    middlewares = dynamic["http"]["middlewares"]
    default_limit = middlewares["api-body-limit"]["buffering"]["maxRequestBodyBytes"]
    upload_limit = middlewares["api-upload-body-limit"]["buffering"]["maxRequestBodyBytes"]
    assert 0 < default_limit <= 1024 * 1024
    assert default_limit < upload_limit <= 12 * 1024 * 1024


def test_dev_compose_runtime_uses_only_app_database_url() -> None:
    raw = DEV_COMPOSE.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    services = data["services"]
    assert "POSTGRES_SYSTEM_PASSWORD" not in raw
    assert "SYSTEM_DATABASE_URL" not in raw
    postgres_env = services["postgres"]["environment"]
    assert "POSTGRES_SYSTEM_PASSWORD" not in postgres_env
    for name in ("worker", "scheduler"):
        env = services[name]["environment"]
        assert "MIGRATION_DATABASE_URL" not in env, name
        assert "SYSTEM_DATABASE_URL" not in env, name
        assert "SYSTEM_STEP_UP_SECRET" not in env, name
        assert "${POSTGRES_APP_USER:-major_app}" in str(env["DATABASE_URL"])


def test_init_script_requires_distinct_app_role_and_nologin_system_role() -> None:
    text = (REPO_ROOT / "infra" / "postgres" / "init" / "01-init-rls-roles.sh").read_text()
    assert "POSTGRES_APP_PASSWORD:-${POSTGRES_PASSWORD" not in text
    assert 'APP_PASSWORD="${POSTGRES_APP_PASSWORD:-}"' in text
    assert 'APP_PASSWORD" = "$POSTGRES_PASSWORD' in text
    assert "POSTGRES_SYSTEM_PASSWORD" not in text
    assert "BYPASSRLS" in text
    assert "NOBYPASSRLS" in text
    assert "NOLOGIN" in text


def test_bootstrap_verifies_downloads_uses_private_tmp_and_no_mock_default() -> None:
    text = BOOTSTRAP.read_text(encoding="utf-8")
    assert "RESTIC_SHA256_AMD64" in text
    assert "sha256sum -c -" in text
    assert "mktemp -d" in text
    assert "/tmp/restic" not in text
    assert "9DC858229FC7DD38854AE2D88D81803C0EBFCD88" in text
    assert "gpg --show-keys" in text
    assert "PAYMENT_PROVIDER=mock" not in text
    assert "SYSTEM_DATABASE_URL" not in text
    assert "POSTGRES_SYSTEM_PASSWORD" not in text
    assert "PG_SYSTEM_PASS" not in text
    assert 'STEP_UP_SECRET="$(gen_alnum 64)"' in text
    assert "SYSTEM_STEP_UP_SECRET=$STEP_UP_SECRET" in text
    assert "python3" in text
    assert "system-step-up.sh" in text
    assert "0057" in text


def test_env_prod_example_has_distinct_placeholders_and_required_payment() -> None:
    text = ENV_EXAMPLE.read_text(encoding="utf-8")
    assert "POSTGRES_APP_PASSWORD=CHANGE_ME_APP" in text
    assert "POSTGRES_SYSTEM_PASSWORD" not in text
    assert "SYSTEM_DATABASE_URL" not in text
    assert "POSTGRES_SYSTEM_USER=major_system" in text
    assert "SYSTEM_STEP_UP_SECRET=CHANGE_ME_STEP_UP" in text
    assert "PAYMENT_PROVIDER=mock" not in text
    assert "PAYMENT_PROVIDER=CHANGE_ME" in text


def test_dev_env_example_has_strong_step_up_secret_and_no_system_login() -> None:
    text = DEV_ENV_EXAMPLE.read_text(encoding="utf-8")
    assert "POSTGRES_SYSTEM_PASSWORD" not in text
    assert "SYSTEM_DATABASE_URL" not in text
    match = re.search(r"^SYSTEM_STEP_UP_SECRET=(\S+)$", text, re.MULTILINE)
    assert match is not None
    assert len(match.group(1)) >= 32


def test_system_step_up_cli_docs_and_migration_0057() -> None:
    assert STEP_UP_CLI.is_file(), "infra/scripts/system-step-up.sh ausente"
    assert os.access(STEP_UP_CLI, os.X_OK), "system-step-up.sh deve ser executável"
    cli_text = STEP_UP_CLI.read_text(encoding="utf-8")
    assert "SYSTEM_STEP_UP_SECRET" in cli_text
    assert "python3" in cli_text

    hardening = HARDENING_DOC.read_text(encoding="utf-8")
    for required in (
        "SYSTEM_STEP_UP_SECRET",
        "X-System-Step-Up-Token",
        "system-step-up.sh",
        "0057",
        "NOLOGIN",
        "60",
    ):
        assert required in hardening, required

    migrations = sorted(
        (REPO_ROOT / "services" / "api" / "migrations" / "versions").glob("0057_*.py")
    )
    assert migrations, "migration 0057 ausente"
    assert "SECURITY DEFINER" in migrations[0].read_text(encoding="utf-8").upper()
