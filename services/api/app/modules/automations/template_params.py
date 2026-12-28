"""Variáveis disponíveis e validação dos parâmetros de template Meta."""

TEMPLATE_VARIABLE_KEYS: tuple[str, ...] = (
    "client_name",
    "first_name",
    "phone",
    "service",
    "collaborator",
    "date",
    "time",
    "checkin_url",
    "checkin_link",
)


def parse_meta_template_params(value: str | None) -> list[str]:
    """Converte ``first_name,service`` em chaves válidas na ordem original."""
    if value is None:
        return []
    raw = value.strip()
    if not raw:
        return []
    keys = [part.strip() for part in raw.split(",")]
    if any(not key for key in keys):
        raise ValueError(
            "Parâmetros do template Meta inválidos: remova chaves vazias."
        )
    unknown = [key for key in keys if key not in TEMPLATE_VARIABLE_KEYS]
    if unknown:
        raise ValueError(
            "Variáveis desconhecidas no template Meta: " + ", ".join(unknown)
        )
    return keys
