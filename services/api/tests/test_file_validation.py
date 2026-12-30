"""Validação de magic bytes dos tipos de anexo permitidos."""

import pytest
from app.core.file_validation import content_matches_declared_type

pytestmark = pytest.mark.security


def test_matches_allowed_magic_bytes() -> None:
    assert content_matches_declared_type("image/jpeg", b"\xff\xd8\xff\xe0...")
    assert content_matches_declared_type(
        "image/png",
        b"\x89PNG\r\n\x1a\nrest",
    )
    assert content_matches_declared_type("application/pdf", b"%PDF-1.7")


def test_rejects_disguised_or_unknown_content() -> None:
    assert not content_matches_declared_type("image/png", b"<html>")
    assert not content_matches_declared_type("image/jpeg", b"%PDF-1.7")
    assert not content_matches_declared_type("text/html", b"<html>")
    assert not content_matches_declared_type("image/png", b"")
