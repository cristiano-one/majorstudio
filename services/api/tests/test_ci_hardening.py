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
ENV_EXAMPLE = REPO_ROOT / "infra" / ".env.prod.example"
BOOTSTRAP = REPO_ROOT / "infra" / "scripts" / "bootstrap-server.sh"
DEPLOY = REPO_ROOT / "infra" / "scripts" / "deploy.sh"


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


def test_zero_leak_security_gate_fails_when_no_tests_collected() -> None:
    text = PIPELINE.read_text(encoding="utf-8")
    assert "|| [ $? -eq 5 ]" not in text
    assert "uv run pytest -q -m security" in text
