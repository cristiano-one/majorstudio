"""Validação de assinatura real (magic bytes) dos anexos permitidos."""

ALLOWED_ATTACHMENT_MIME_TYPES = frozenset(
    {"image/jpeg", "image/png", "application/pdf"}
)


def normalize_content_type(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def content_matches_declared_type(content_type: str, data: bytes) -> bool:
    """Confirma que os bytes iniciais correspondem ao MIME declarado."""
    normalized = normalize_content_type(content_type)
    if normalized == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if normalized == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if normalized == "application/pdf":
        return data.startswith(b"%PDF-")
    return False
