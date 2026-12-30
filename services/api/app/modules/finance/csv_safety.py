"""Neutralização de texto para exportações CSV/XLSX."""

from __future__ import annotations

import re

_ILLEGAL_CONTROL_CHARACTERS = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]"
)
_FORMULA_PREFIXES = ("=", "+", "-", "@")
_RISKY_LEADING_CHARACTERS = (*_FORMULA_PREFIXES, "\t", "\r", "\n")


def sanitize_spreadsheet_text(value: str | None) -> str:
    """Remove controles ilegais e neutraliza fórmulas no início do valor.

    Caracteres de controle C0/C1 (exceto tab/CR/LF, tratados como prefixo
    perigoso) são removidos para que não escondam um operador de fórmula nem
    quebrem a geração de XLSX no openpyxl. Quando o primeiro caractere não
    for espaço em branco e for um operador de fórmula, ou quando o valor
    começar com tab/CR/LF, o texto recebe um apóstrofo inicial para ser
    tratado como literal pela planilha.
    """
    if value is None:
        return ""
    cleaned = _ILLEGAL_CONTROL_CHARACTERS.sub("", value)
    stripped = cleaned.lstrip()
    if cleaned and (
        cleaned[0] in _RISKY_LEADING_CHARACTERS
        or (stripped and stripped[0] in _FORMULA_PREFIXES)
    ):
        return f"'{cleaned}"
    return cleaned
