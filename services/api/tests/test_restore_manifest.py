"""Regressão: restore só aceita o dump declarado e verificado no MANIFEST.txt."""

import hashlib
import io
import os
import subprocess
import tarfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.security

REPO_ROOT = Path(__file__).resolve().parents[3]
COMMON = REPO_ROOT / "infra" / "scripts" / "common.sh"
RESTORE_PACKAGE = REPO_ROOT / "infra" / "scripts" / "restore-package.sh"
RESTORE_POSTGRES = REPO_ROOT / "infra" / "scripts" / "restore-postgres.sh"
BACKUP_PACKAGE = REPO_ROOT / "infra" / "scripts" / "backup-package.sh"
RESTORE_FROM_LOCAL = REPO_ROOT / "infra" / "scripts" / "restore-from-local.sh"
BACKUP_TO_LOCAL = REPO_ROOT / "infra" / "scripts" / "backup-to-local.sh"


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


def _run_common(function: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "bash",
            "-c",
            f'source "$1"; shift; {function} "$@"',
            "_",
            str(COMMON),
            *args,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _make_tar(path: Path, entries: dict[str, bytes | None]) -> Path:
    """Cria tar com entradas dadas; valor None cria symlink para /etc/passwd."""
    with tarfile.open(path, "w") as archive:
        for name, content in entries.items():
            if content is None:
                info = tarfile.TarInfo(name)
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/passwd"
                archive.addfile(info)
            else:
                info = tarfile.TarInfo(name)
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
    return path


def _make_package(directory: Path, *, include_storage: bool) -> tuple[Path, str]:
    dump_name = "major-20260101-030000.dump"
    dump_bytes = b"legitimate-dump"
    manifest = "\n".join(
        [
            "format=1",
            f"dump_file={dump_name}",
            f"dump_sha256={hashlib.sha256(dump_bytes).hexdigest()}",
            f"dump_bytes={len(dump_bytes)}",
            "",
        ]
    ).encode()
    entries: dict[str, bytes | None] = {
        "MANIFEST.txt": manifest,
        dump_name: dump_bytes,
    }
    if include_storage:
        entries["storage-snapshot/clinic/file.bin"] = b"raw-pii"
    tar_path = _make_tar(directory / "major-test.tar", entries)
    digest = hashlib.sha256(tar_path.read_bytes()).hexdigest()
    return tar_path, digest


def test_validate_backup_tar_accepts_layout_and_rejects_unsafe_members(tmp_path: Path) -> None:
    good = _make_tar(
        tmp_path / "good.tar",
        {
            "MANIFEST.txt": b"x",
            "major-20260101-030000.dump": b"dump",
            "storage-snapshot/a/file.txt": b"data",
        },
    )
    ok = _run_common("validate_backup_tar", str(good))
    assert ok.returncode == 0, ok.stderr

    unexpected = _make_tar(
        tmp_path / "unexpected.tar",
        {"MANIFEST.txt": b"x", "evil.sh": b"#!/bin/sh"},
    )
    bad = _run_common("validate_backup_tar", str(unexpected))
    assert bad.returncode != 0
    assert "inesperada" in bad.stderr

    traversal = _make_tar(
        tmp_path / "traversal.tar",
        {"MANIFEST.txt": b"x", "../outside.txt": b"x"},
    )
    bad = _run_common("validate_backup_tar", str(traversal))
    assert bad.returncode != 0
    assert "inválido" in bad.stderr

    absolute = _make_tar(
        tmp_path / "absolute.tar",
        {"MANIFEST.txt": b"x", "/etc/passwd": b"x"},
    )
    bad = _run_common("validate_backup_tar", str(absolute))
    assert bad.returncode != 0

    symlink = _make_tar(
        tmp_path / "symlink.tar",
        {"MANIFEST.txt": b"x", "major-20260101-030000.dump": None},
    )
    bad = _run_common("validate_backup_tar", str(symlink))
    assert bad.returncode != 0
    assert "não permitido" in bad.stderr


def test_package_checksum_required_and_sidecar_verified(tmp_path: Path) -> None:
    archive = _make_tar(tmp_path / "pkg.tar", {"MANIFEST.txt": b"x"})
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()

    missing = _run_common("verify_package_checksum", str(archive))
    assert missing.returncode != 0
    assert "obrigatório" in missing.stderr

    (tmp_path / "pkg.tar.sha256").write_text(f"{digest}  pkg.tar\n", encoding="utf-8")
    ok = _run_common("verify_package_checksum", str(archive))
    assert ok.returncode == 0, ok.stderr

    (tmp_path / "pkg.tar.sha256").write_text(f"{'0' * 64}  pkg.tar\n", encoding="utf-8")
    mismatch = _run_common("verify_package_checksum", str(archive))
    assert mismatch.returncode != 0
    assert "diverge" in mismatch.stderr


def test_dump_checksum_requires_sidecar_manifest_or_option(tmp_path: Path) -> None:
    dump = tmp_path / "major-20260101-030000.dump"
    dump.write_bytes(b"dump-data")
    digest = hashlib.sha256(b"dump-data").hexdigest()

    missing = _run_common("verify_dump_checksum", str(dump))
    assert missing.returncode != 0
    assert "obrigatório" in missing.stderr

    ok = _run_common("verify_dump_checksum", str(dump), digest)
    assert ok.returncode == 0, ok.stderr

    dump.write_bytes(b"tampered")
    mismatch = _run_common("verify_dump_checksum", str(dump), digest)
    assert mismatch.returncode != 0
    assert "diverge" in mismatch.stderr


def _write_env(tmp_path: Path) -> Path:
    env_file = tmp_path / "infra.env"
    env_file.write_text("POSTGRES_DB=major\nPOSTGRES_USER=major\n", encoding="utf-8")
    env_file.chmod(0o600)
    return env_file


def test_restore_package_rejects_neutralize_with_storage_snapshot(tmp_path: Path) -> None:
    tar_path, digest = _make_package(tmp_path, include_storage=True)
    env_file = _write_env(tmp_path)
    result = subprocess.run(
        [
            "bash",
            str(RESTORE_PACKAGE),
            str(tar_path),
            "--neutralize",
            "--yes",
            f"--sha256={digest}",
        ],
        env={
            **os.environ,
            "MAJOR_ENV_FILE": str(env_file),
            "BACKUP_DIR": str(tmp_path / "backups"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "storage-snapshot" in result.stderr
    assert "db-only" in result.stderr
    # Não deve ter chegado a parar/alterar serviços.
    assert "Parando serviços" not in result.stderr


def test_restore_package_rejects_tampered_archive_before_extract(tmp_path: Path) -> None:
    tar_path, _ = _make_package(tmp_path, include_storage=False)
    env_file = _write_env(tmp_path)
    result = subprocess.run(
        [
            "bash",
            str(RESTORE_PACKAGE),
            str(tar_path),
            "--yes",
            f"--sha256={'0' * 64}",
        ],
        env={
            **os.environ,
            "MAJOR_ENV_FILE": str(env_file),
            "BACKUP_DIR": str(tmp_path / "backups"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "SHA-256" in result.stderr
    assert "Extraindo pacote" not in result.stderr


def test_restore_package_rejects_unexpected_tar_member(tmp_path: Path) -> None:
    tar_path = _make_tar(
        tmp_path / "evil.tar",
        {"MANIFEST.txt": b"x", "major-20260101-030000.dump": b"x", "evil.sh": b"x"},
    )
    digest = hashlib.sha256(tar_path.read_bytes()).hexdigest()
    env_file = _write_env(tmp_path)
    result = subprocess.run(
        [
            "bash",
            str(RESTORE_PACKAGE),
            str(tar_path),
            "--yes",
            f"--sha256={digest}",
        ],
        env={
            **os.environ,
            "MAJOR_ENV_FILE": str(env_file),
            "BACKUP_DIR": str(tmp_path / "backups"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "inesperada" in result.stderr
    assert "Extraindo pacote" not in result.stderr


def test_restore_postgres_requires_and_verifies_checksum(tmp_path: Path) -> None:
    dump = tmp_path / "major-20260101-030000.dump"
    dump.write_bytes(b"dump-data")
    env_file = _write_env(tmp_path)
    base_env = {
        **os.environ,
        "MAJOR_ENV_FILE": str(env_file),
    }

    missing = subprocess.run(
        ["bash", str(RESTORE_POSTGRES), str(dump), "--yes"],
        env=base_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing.returncode != 0
    assert "checksum SHA-256 obrigatório" in missing.stderr

    digest = hashlib.sha256(b"dump-data").hexdigest()
    sidecar = tmp_path / "major-20260101-030000.dump.sha256"
    sidecar.write_text(f"{'0' * 64}  {dump.name}\n", encoding="utf-8")
    mismatch = subprocess.run(
        ["bash", str(RESTORE_POSTGRES), str(dump), "--yes"],
        env=base_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert mismatch.returncode != 0
    assert "diverge" in mismatch.stderr

    sidecar.write_text(f"{digest}  {dump.name}\n", encoding="utf-8")
    assert sidecar.read_text(encoding="utf-8").startswith(digest)


def test_backup_and_restore_scripts_harden_permissions_and_acl() -> None:
    backup_pkg = BACKUP_PACKAGE.read_text(encoding="utf-8")
    assert "umask 077" in backup_pkg
    assert 'install -m 600 /dev/null "$TAR_TMP"' in backup_pkg
    assert "TAR_SHA" in backup_pkg and ".sha256" in backup_pkg

    backup_local = BACKUP_TO_LOCAL.read_text(encoding="utf-8")
    assert "umask 077" in backup_local
    assert "chmod 600" in backup_local
    assert ".sha256" in backup_local

    restore_local = RESTORE_FROM_LOCAL.read_text(encoding="utf-8")
    assert "umask 077" in restore_local
    assert "chmod 700 '$REMOTE_DIR'" in restore_local
    assert "--chmod=F600" in restore_local
    assert "storage-snapshot" in restore_local
    assert "--sha256=$LOCAL_SHA_INPUT" in restore_local

    restore_pkg = RESTORE_PACKAGE.read_text(encoding="utf-8")
    assert "verify_package_checksum" in restore_pkg
    assert "validate_backup_tar" in restore_pkg
    assert "reapply_restore_privileges" in restore_pkg
    assert "--no-privileges" not in restore_pkg
    assert "storage-snapshot" in restore_pkg
    assert "db-only" in restore_pkg
    assert "--profile migrations" in restore_pkg

    restore_pg = RESTORE_POSTGRES.read_text(encoding="utf-8")
    assert "verify_dump_checksum" in restore_pg
    assert "reapply_restore_privileges" in restore_pg
    assert "--no-privileges" not in restore_pg

    common = COMMON.read_text(encoding="utf-8")
    assert "REVOKE UPDATE, DELETE ON TABLE public.audit_logs" in common
    assert "resolve_tenant_id_by_slug(text)" in common
    assert "waba_has_other_connected_whatsapp_account(text, uuid)" in common
    assert "validate_backup_tar" in common
    assert "verify_package_checksum" in common
    assert "verify_dump_checksum" in common


def test_backup_scripts_expose_full_and_db_only_options() -> None:
    backup = (REPO_ROOT / "infra" / "scripts" / "backup.sh").read_text(encoding="utf-8")
    restore = (REPO_ROOT / "infra" / "scripts" / "restore.sh").read_text(encoding="utf-8")
    test_restore = (REPO_ROOT / "infra" / "scripts" / "test-restore.sh").read_text(
        encoding="utf-8"
    )
    assert "--full" in backup and "--db-only" in backup
    assert "-db-only" in backup  # tag separada para não deslocar snapshots integrais
    assert "--allow-db-only" in restore
    assert "medical_record_attachments" in test_restore
    assert "storage-snapshot" in test_restore


def test_backup_to_local_rejects_conflicting_modes() -> None:
    result = subprocess.run(
        ["bash", str(BACKUP_TO_LOCAL), "prod-1", "--full", "--db-only"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "apenas uma opção" in result.stderr


def test_backup_package_rejects_conflicting_modes(tmp_path: Path) -> None:
    missing_env = tmp_path / "missing.env"
    result = subprocess.run(
        ["bash", str(BACKUP_PACKAGE), "--full", "--db-only"],
        env={**os.environ, "MAJOR_ENV_FILE": str(missing_env)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "apenas uma opção" in result.stderr


def test_backup_package_full_requires_storage_before_dump(tmp_path: Path) -> None:
    env_file = tmp_path / "infra.env"
    env_file.write_text(
        "POSTGRES_DB=major\nPOSTGRES_USER=major\nSTORAGE_PROVIDER=local\n",
        encoding="utf-8",
    )
    env_file.chmod(0o600)
    out_dir = tmp_path / "local"
    result = subprocess.run(
        ["bash", str(BACKUP_PACKAGE), "--full"],
        env={
            **os.environ,
            "MAJOR_ENV_FILE": str(env_file),
            "BACKUP_LOCAL_DIR": str(out_dir),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "modo --full exige" in result.stderr
    assert "== pg_dump ==" not in result.stderr


def test_restore_package_full_requires_storage_before_destructive_steps(
    tmp_path: Path,
) -> None:
    tar_path, digest = _make_package(tmp_path, include_storage=True)
    env_file = _write_env(tmp_path)
    result = subprocess.run(
        [
            "bash",
            str(RESTORE_PACKAGE),
            str(tar_path),
            "--yes",
            f"--sha256={digest}",
        ],
        env={
            **os.environ,
            "MAJOR_ENV_FILE": str(env_file),
            "BACKUP_DIR": str(tmp_path / "backups"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "storage não está configurado" in result.stderr
    assert "Parando serviços" not in result.stderr
    assert "Dump de segurança" not in result.stderr
