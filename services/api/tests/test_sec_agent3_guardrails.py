"""Regressões de guardrails da IA: URLs e limites de período (Agente 3)."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.models import UserRole
from app.modules.ai.agent import (
    consultar_caixa,
    consultar_minha_comissao,
    ranking_comissoes,
    relatorio_atendimentos,
    resumo_financeiro,
)
from app.modules.ai.llm import _safe_reply, _urls

pytestmark = [pytest.mark.security]


def _ctx(*, role: UserRole = UserRole.OWNER) -> SimpleNamespace:
    deps = SimpleNamespace(
        principal=SimpleNamespace(
            role=role,
            tenant_id=uuid4(),
            user_id=uuid4(),
        ),
        session=None,
    )
    return SimpleNamespace(deps=deps)


@pytest.mark.parametrize(
    "candidate",
    (
        "Olá! Veja HTTPS://evil.example",
        "Olá! Veja Http://evil.example/phish",
        "Olá! Veja www.evil.example",
        "Olá! Acesse evil.example/agenda",
        "Olá! Acesse golpe.com.br",
        "Olá! Acesse https://major.test/public/demo/extra",
    ),
)
def test_safe_reply_rejects_link_like_tokens_not_in_base(candidate: str) -> None:
    assert _safe_reply(intent="greeting", base_reply="Olá!", candidate=candidate) is None


def test_safe_reply_accepts_only_exact_base_url() -> None:
    base = "Agende em https://major.test/public/demo por 20 minutos."
    assert (
        _safe_reply(
            intent="booking",
            base_reply=base,
            candidate="Claro! Link: https://major.test/public/demo",
        )
        is not None
    )
    # Esquema/domínio diferente ou capitalizado não coincide com a allowlist.
    assert (
        _safe_reply(
            intent="booking",
            base_reply=base,
            candidate="Claro! Link: HTTPS://major.test/public/demo",
        )
        is None
    )


def test_url_extraction_finds_case_insensitive_and_bare_links() -> None:
    text = (
        "Veja HTTPS://evil.example, www.evil.example e evil.example/x. "
        "Também https://major.test/public/demo."
    )
    urls = _urls(text)
    assert "HTTPS://evil.example" in urls
    assert "www.evil.example" in urls
    assert "evil.example/x" in urls
    assert "https://major.test/public/demo" in urls


async def test_report_tools_reject_unbounded_date_ranges() -> None:
    ctx = _ctx(role=UserRole.OWNER)

    agenda_report = await relatorio_atendimentos(
        ctx,
        data_inicio="2025-01-01",
        data_fim="2027-01-01",
    )
    assert "31 dias" in agenda_report

    for call in (
        resumo_financeiro(
            ctx,
            data_inicio="2025-01-01",
            data_fim="2027-01-01",
        ),
        consultar_caixa(
            ctx,
            data_inicio="2025-01-01",
            data_fim="2027-01-01",
        ),
        ranking_comissoes(
            ctx,
            data_inicio="2025-01-01",
            data_fim="2027-01-01",
        ),
        consultar_minha_comissao(
            ctx,
            data_inicio="2025-01-01",
            data_fim="2027-01-01",
        ),
    ):
        reply = await call
        assert "366 dias" in reply


async def test_report_tools_still_reject_inverted_ranges() -> None:
    ctx = _ctx(role=UserRole.OWNER)
    reply = await relatorio_atendimentos(
        ctx,
        data_inicio="2027-01-02",
        data_fim="2027-01-01",
    )
    assert "anterior" in reply
