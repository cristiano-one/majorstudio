"""Detecção de palavras seguras de opt-out no WhatsApp."""

import pytest
from app.modules.ai.service import is_whatsapp_opt_out

pytestmark = [pytest.mark.security]


@pytest.mark.parametrize(
    "text",
    [
        "SAIR",
        "sair!",
        " Parar ",
        "PARAR.",
        "stop",
        "STOP!",
        "unsubscribe",
        "Descadastrar",
        "Quero remover meu número",
        "remover meu numero",
        "Não quero receber mensagens",
        "parar mensagens",
        "sair da lista",
        "pare de enviar mensagens",
        "cancelar mensagens",
    ],
)
def test_recognizes_safe_opt_out_messages(text: str) -> None:
    assert is_whatsapp_opt_out(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Oi",
        "Quero agendar um horário",
        "cancelar agendamento",
        "Quero cancelar meu horário",
        "cancelar horário",
        "preparar",
        "Não quero cancelar meu agendamento",
        "Qual o valor do corte?",
    ],
)
def test_does_not_misclassify_cancellation_or_regular_messages(text: str) -> None:
    assert is_whatsapp_opt_out(text) is False
