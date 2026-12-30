"""Regressão: restore só aceita o dump declarado e verificado no MANIFEST.txt."""

import hashlib
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.security

REPO_ROOT = Path(__file__).resolve().parents[3]
COMMON = REPO_ROOT / "infra" / "scripts" / "common.sh"


def _write_manifest(directory: Path, dump_name: str, content: bytes) -> Path:
    dump = directory / dump_name
    dump.write_bytes(content)
    manifest = directory / "MANIFEST.txt"
    manifest.write_text(
        "\n".join(
            [
                "format=1",
                f"dump_file={dump_name}",
                f"dump_sha256={hashlib.sha256(content).hexdigest()}",
                f"dump_bytes={len(content)}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return manifest


def _resolve(manifest: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "bash",
            "-c",
            f'source "{COMMON}"; resolve_manifest_dump "$1"',
            "_",
            str(manifest),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_resolver_uses_manifest_dump_and_ignores_newer_attachment(
    tmp_path: Path,
) -> None:
    manifest = _write_manifest(
        tmp_path,
        "major-20260101-030000.dump",
        b"legitimate-dump",
    )
    (tmp_path / "major-20991231-235959.dump").write_bytes(b"attacker-dump")

    result = _resolve(manifest)

    assert result.returncode == 0, result.stderr
    assert Path(result.stdout.strip()) == tmp_path / "major-20260101-030000.dump"


def test_resolver_rejects_tampered_dump(tmp_path: Path) -> None:
    manifest = _write_manifest(
        tmp_path,
        "major-20260101-030000.dump",
        b"legitimate-dump",
    )
    (tmp_path / "major-20260101-030000.dump").write_bytes(b"tampered-dump!!")

    result = _resolve(manifest)

    assert result.returncode != 0
    assert "SHA-256" in result.stderr


def test_resolver_rejects_path_traversal_and_symlink(tmp_path: Path) -> None:
    outside = tmp_path / "outside.dump"
    outside.write_bytes(b"outside")

    manifest = tmp_path / "MANIFEST.txt"
    manifest.write_text(
        f"format=1\ndump_file=../outside.dump\n"
        f"dump_sha256={hashlib.sha256(b'outside').hexdigest()}\n"
        f"dump_bytes={len(b'outside')}\n",
        encoding="utf-8",
    )
    traversal = _resolve(manifest)
    assert traversal.returncode != 0
    assert "dump_file inválido" in traversal.stderr

    target = tmp_path / "major-20260101-030000.dump"
    target.write_bytes(b"legitimate")
    link = tmp_path / "major-link.dump"
    link.symlink_to(target)
    manifest.write_text(
        "format=1\ndump_file=major-link.dump\n"
        f"dump_sha256={hashlib.sha256(b'legitimate').hexdigest()}\n"
        f"dump_bytes={len(b'legitimate')}\n",
        encoding="utf-8",
    )
    symlink = _resolve(manifest)
    assert symlink.returncode != 0
