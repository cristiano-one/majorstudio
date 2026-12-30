#!/usr/bin/env python3
# ==============================================================================
# Major — Sanitiza PII da base para homologação / dev
# ==============================================================================
# Anonimiza nomes, telefones, e-mails, endereços, notas clínicas, conversas de
# IA, auditoria, notas fiscais (payload), textos livres financeiros e conexões
# WhatsApp. Remove segredos (chaves de IA, tokens).
# Destrutivo: roda numa transação e exige --yes.
#
# Conexão: usa MIGRATION_DATABASE_URL (role owner ou com BYPASSRLS) —
# obrigatório para alcançar TODOS os tenants. NÃO há fallback para
# DATABASE_URL (role major_app sujeito a RLS). Ex.:
#
#   # dentro do serviço one-off de migrations (owner) ou do host com .env:
#   docker compose --env-file .env -f infra/compose/docker-compose.prod.yml \
#     --profile migrations run --rm --no-deps -T --entrypoint python \
#     migrate - --yes < infra/scripts/sanitize-db.py
#
#   set -a; source .env; set +a
#   services/api/.venv/bin/python infra/scripts/sanitize-db.py --yes
#
# Senha de homologação (todos os usuários): Major@Homolog123
# ==============================================================================

import asyncio
import os
import sys
from dataclasses import dataclass

import asyncpg

# Hash Argon2id de "Major@Homolog123" (não é segredo; gerado com o pwdlib do app).
_HOMOLOG_PASSWORD_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$DDns9gRQksdoqCSYPpUDkA"
    "$+hBKCrke5bYVLRC3pxKj8u3YTioPoGRoIS/jFBHfTtY"
)

_FISCAL_REDACTED_PAYLOAD = '{"redacted": true}'


class SanitizationError(RuntimeError):
    """Falha de verificação da sanitização (transação é revertida)."""


@dataclass(frozen=True)
class Operation:
    label: str
    table: str
    sql: str
    params: tuple[object, ...] = ()


def _dsn() -> str:
    raw = os.environ.get("MIGRATION_DATABASE_URL")
    if not raw:
        print(
            "ERRO: defina MIGRATION_DATABASE_URL (role owner ou com BYPASSRLS); "
            "DATABASE_URL não é aceito (RLS esconderia linhas).",
            file=sys.stderr,
        )
        sys.exit(2)
    # asyncpg espera 'postgresql://...', sem o driver SQLAlchemy no esquema.
    return raw.replace("postgresql+asyncpg://", "postgresql://").replace(
        "postgresql+psycopg://", "postgresql://"
    )


# Cada operação: (rótulo, tabela, SQL, params). SQL usa $1 para o hash fixo de senha.
_OPERATIONS: tuple[Operation, ...] = (
    # --- Clientes -----------------------------------------------------------
    Operation(
        "clients (nome/telefone/email/endereço/notas)",
        "clients",
        """
        UPDATE clients c
        SET full_name = 'Cliente ' || r.rn,
            phone = '1199999' || lpad((r.rn % 10000)::text, 4, '0'),
            email = 'cliente' || r.rn || '@major.test',
            birth_date = NULL,
            address_zip = NULL,
            address_street = NULL,
            address_number = NULL,
            address_complement = NULL,
            address_neighborhood = NULL,
            address_city = NULL,
            address_state = NULL,
            notes_encrypted = NULL
        FROM (
            SELECT id, row_number() OVER (PARTITION BY tenant_id ORDER BY created_at) AS rn
            FROM clients
        ) r
        WHERE c.id = r.id
        """,
    ),
    # --- Usuários (e-mail único por tenant preservado; senha resetada) -------
    Operation(
        "users (nome/email/senha de homologação)",
        "users",
        """
        UPDATE users u
        SET full_name = 'Usuario ' || r.rn,
            email = 'usuario' || r.rn || '@major.test',
            hashed_password = $1
        FROM (
            SELECT id, row_number() OVER (PARTITION BY tenant_id ORDER BY created_at) AS rn
            FROM users
        ) r
        WHERE u.id = r.id
        """,
        (_HOMOLOG_PASSWORD_HASH,),
    ),
    # --- Tenants (nome/empresa e slug) --------------------------------------
    Operation(
        "tenants (nome e slug)",
        "tenants",
        """
        UPDATE tenants t
        SET name = 'Clinica Demo ' || r.rn,
            slug = 'clinica-' || replace(t.id::text, '-', '')
        FROM (
            SELECT id, row_number() OVER (ORDER BY created_at) AS rn
            FROM tenants
        ) r
        WHERE t.id = r.id
        """,
    ),
    # --- Configurações do tenant (textos livres + e-mail fiscal + chave IA) --
    Operation(
        "tenant_settings (textos do agente, fiscal e chave de IA)",
        "tenant_settings",
        """
        UPDATE tenant_settings
        SET agent_welcome_message = NULL,
            agent_knowledge = NULL,
            agent_cancellation_policy = NULL,
            agent_address_info = NULL,
            agent_upsell = NULL,
            fiscal_email = 'fiscal@' || replace(tenant_id::text, '-', '') || '.major.test',
            fiscal_municipality = NULL,
            ai_api_key_encrypted = NULL
        """,
    ),
    # --- Prontuário (notas clínicas e anexos são PII: apagados) ---------------
    Operation(
        "medical_record_attachments (apagados — metadados dos arquivos)",
        "medical_record_attachments",
        "DELETE FROM medical_record_attachments",
    ),
    Operation(
        "medical_records (apagados — notas clínicas são PII)",
        "medical_records",
        "DELETE FROM medical_records",
    ),
    # --- Agendamentos (nome informado e notas) -------------------------------
    Operation(
        "appointments (client_name e notas)",
        "appointments",
        "UPDATE appointments SET client_name = NULL, notes = NULL",
    ),
    # --- Notas cifradas dos eventos de score ---------------------------------
    Operation(
        "client_score_events (notas)",
        "client_score_events",
        "UPDATE client_score_events SET notes_encrypted = NULL",
    ),
    # --- LGPD (IP do consentimento) ------------------------------------------
    Operation(
        "lgpd_consents (ip_address)",
        "lgpd_consents",
        "UPDATE lgpd_consents SET ip_address = NULL",
    ),
    # --- Conversas da MAJOR IA (apagadas: conteúdo = PII) ---------------------
    Operation(
        "ai_messages (apagadas)",
        "ai_messages",
        "DELETE FROM ai_messages",
    ),
    Operation(
        "ai_conversations (apagadas)",
        "ai_conversations",
        "DELETE FROM ai_conversations",
    ),
    # --- Auditoria (apagada: IP, ator e details JSONB) -----------------------
    Operation(
        "audit_logs (apagados)",
        "audit_logs",
        "DELETE FROM audit_logs",
    ),
    # --- WhatsApp (conexões apagadas: tokens e números da clínica) -----------
    Operation(
        "tenant_whatsapp_accounts (apagadas)",
        "tenant_whatsapp_accounts",
        "DELETE FROM tenant_whatsapp_accounts",
    ),
    # --- Textos livres financeiros (podem conter nome de cliente) ------------
    Operation(
        "financial_entries (description)",
        "financial_entries",
        "UPDATE financial_entries SET description = 'Lancamento ' || replace(id::text, '-', '')",
    ),
    Operation(
        "payroll_entries (description)",
        "payroll_entries",
        "UPDATE payroll_entries SET description = 'Lancamento ' || replace(id::text, '-', '')",
    ),
    Operation(
        "sale_items (description)",
        "sale_items",
        "UPDATE sale_items SET description = 'Item ' || replace(id::text, '-', '')",
    ),
    Operation(
        "sales (notes)",
        "sales",
        "UPDATE sales SET notes = NULL",
    ),
    # --- Nota fiscal: payload JSON contém nome do cliente, itens e e-mail -----
    Operation(
        "fiscal_invoices (payload redigido)",
        "fiscal_invoices",
        "UPDATE fiscal_invoices SET payload = '{\"redacted\": true}'",
    ),
    # --- Demais textos livres que podem conter PII ---------------------------
    Operation(
        "cash_register_sessions (notes/closing_notes)",
        "cash_register_sessions",
        "UPDATE cash_register_sessions SET notes = NULL, closing_notes = NULL",
    ),
    Operation(
        "automation_runs (error)",
        "automation_runs",
        "UPDATE automation_runs SET error = NULL",
    ),
    Operation(
        "tenant_payments (notes)",
        "tenant_payments",
        "UPDATE tenant_payments SET notes = NULL",
    ),
    Operation(
        "tithe_deliveries (note)",
        "tithe_deliveries",
        "UPDATE tithe_deliveries SET note = NULL",
    ),
    Operation(
        "client_credit_usages (note)",
        "client_credit_usages",
        "UPDATE client_credit_usages SET note = NULL",
    ),
    Operation(
        "stock_movements (supplier_name/supplier_tax_id/reason)",
        "stock_movements",
        "UPDATE stock_movements SET supplier_name = NULL, supplier_tax_id = NULL, reason = NULL",
    ),
    Operation(
        "tenant_billing (blocked_reason)",
        "tenant_billing",
        "UPDATE tenant_billing SET blocked_reason = NULL",
    ),
)

# Contagens estáticas por tabela (SQL sempre literal, sem interpolação).
_COUNT_SQL: dict[str, str] = {
    "clients": "SELECT count(*) FROM clients",
    "users": "SELECT count(*) FROM users",
    "tenants": "SELECT count(*) FROM tenants",
    "tenant_settings": "SELECT count(*) FROM tenant_settings",
    "medical_record_attachments": "SELECT count(*) FROM medical_record_attachments",
    "medical_records": "SELECT count(*) FROM medical_records",
    "appointments": "SELECT count(*) FROM appointments",
    "client_score_events": "SELECT count(*) FROM client_score_events",
    "lgpd_consents": "SELECT count(*) FROM lgpd_consents",
    "ai_messages": "SELECT count(*) FROM ai_messages",
    "ai_conversations": "SELECT count(*) FROM ai_conversations",
    "audit_logs": "SELECT count(*) FROM audit_logs",
    "tenant_whatsapp_accounts": "SELECT count(*) FROM tenant_whatsapp_accounts",
    "financial_entries": "SELECT count(*) FROM financial_entries",
    "payroll_entries": "SELECT count(*) FROM payroll_entries",
    "sale_items": "SELECT count(*) FROM sale_items",
    "sales": "SELECT count(*) FROM sales",
    "fiscal_invoices": "SELECT count(*) FROM fiscal_invoices",
    "cash_register_sessions": "SELECT count(*) FROM cash_register_sessions",
    "automation_runs": "SELECT count(*) FROM automation_runs",
    "tenant_payments": "SELECT count(*) FROM tenant_payments",
    "tithe_deliveries": "SELECT count(*) FROM tithe_deliveries",
    "client_credit_usages": "SELECT count(*) FROM client_credit_usages",
    "stock_movements": "SELECT count(*) FROM stock_movements",
    "tenant_billing": "SELECT count(*) FROM tenant_billing",
}

# Captura nomes originais de clientes antes de sobrescrever (para a checagem final).
_CAPTURE_ORIGINAL_CLIENT_NAMES_SQL = """
CREATE TEMP TABLE _sanitize_original_client_names ON COMMIT DROP AS
SELECT DISTINCT btrim(full_name) AS name
FROM clients
WHERE length(btrim(full_name)) >= 3
"""

# Verificações dentro da transação: cada consulta deve retornar 0.
_VERIFICATIONS: tuple[tuple[str, str, tuple[object, ...]], ...] = (
    (
        "clients",
        """
        SELECT count(*) FROM clients
        WHERE full_name NOT LIKE 'Cliente %'
           OR phone NOT LIKE '1199999%'
           OR email IS NULL
           OR email NOT LIKE 'cliente%@major.test'
           OR birth_date IS NOT NULL
           OR address_zip IS NOT NULL
           OR address_street IS NOT NULL
           OR address_number IS NOT NULL
           OR address_complement IS NOT NULL
           OR address_neighborhood IS NOT NULL
           OR address_city IS NOT NULL
           OR address_state IS NOT NULL
           OR notes_encrypted IS NOT NULL
        """,
        (),
    ),
    (
        "users",
        """
        SELECT count(*) FROM users
        WHERE full_name NOT LIKE 'Usuario %'
           OR email NOT LIKE 'usuario%@major.test'
           OR hashed_password <> $1
        """,
        (_HOMOLOG_PASSWORD_HASH,),
    ),
    (
        "tenants",
        """
        SELECT count(*) FROM tenants
        WHERE name NOT LIKE 'Clinica Demo %'
           OR slug NOT LIKE 'clinica-%'
        """,
        (),
    ),
    (
        "tenant_settings",
        """
        SELECT count(*) FROM tenant_settings
        WHERE agent_welcome_message IS NOT NULL
           OR agent_knowledge IS NOT NULL
           OR agent_cancellation_policy IS NOT NULL
           OR agent_address_info IS NOT NULL
           OR agent_upsell IS NOT NULL
           OR fiscal_email IS NULL
           OR fiscal_email NOT LIKE 'fiscal@%major.test'
           OR fiscal_municipality IS NOT NULL
           OR ai_api_key_encrypted IS NOT NULL
        """,
        (),
    ),
    (
        "medical_record_attachments",
        "SELECT count(*) FROM medical_record_attachments",
        (),
    ),
    ("medical_records", "SELECT count(*) FROM medical_records", ()),
    (
        "appointments",
        "SELECT count(*) FROM appointments WHERE client_name IS NOT NULL OR notes IS NOT NULL",
        (),
    ),
    (
        "client_score_events",
        "SELECT count(*) FROM client_score_events WHERE notes_encrypted IS NOT NULL",
        (),
    ),
    (
        "lgpd_consents",
        "SELECT count(*) FROM lgpd_consents WHERE ip_address IS NOT NULL",
        (),
    ),
    ("ai_messages", "SELECT count(*) FROM ai_messages", ()),
    ("ai_conversations", "SELECT count(*) FROM ai_conversations", ()),
    ("audit_logs", "SELECT count(*) FROM audit_logs", ()),
    ("tenant_whatsapp_accounts", "SELECT count(*) FROM tenant_whatsapp_accounts", ()),
    (
        "financial_entries",
        "SELECT count(*) FROM financial_entries WHERE description NOT LIKE 'Lancamento %'",
        (),
    ),
    (
        "payroll_entries",
        "SELECT count(*) FROM payroll_entries WHERE description NOT LIKE 'Lancamento %'",
        (),
    ),
    (
        "sale_items",
        "SELECT count(*) FROM sale_items WHERE description NOT LIKE 'Item %'",
        (),
    ),
    ("sales", "SELECT count(*) FROM sales WHERE notes IS NOT NULL", ()),
    (
        "fiscal_invoices",
        "SELECT count(*) FROM fiscal_invoices WHERE payload <> $1",
        (_FISCAL_REDACTED_PAYLOAD,),
    ),
    (
        "cash_register_sessions",
        """
        SELECT count(*) FROM cash_register_sessions
        WHERE notes IS NOT NULL OR closing_notes IS NOT NULL
        """,
        (),
    ),
    (
        "automation_runs",
        "SELECT count(*) FROM automation_runs WHERE error IS NOT NULL",
        (),
    ),
    (
        "tenant_payments",
        "SELECT count(*) FROM tenant_payments WHERE notes IS NOT NULL",
        (),
    ),
    (
        "tithe_deliveries",
        "SELECT count(*) FROM tithe_deliveries WHERE note IS NOT NULL",
        (),
    ),
    (
        "client_credit_usages",
        "SELECT count(*) FROM client_credit_usages WHERE note IS NOT NULL",
        (),
    ),
    (
        "stock_movements",
        """
        SELECT count(*) FROM stock_movements
        WHERE supplier_name IS NOT NULL
           OR supplier_tax_id IS NOT NULL
           OR reason IS NOT NULL
        """,
        (),
    ),
    (
        "tenant_billing",
        "SELECT count(*) FROM tenant_billing WHERE blocked_reason IS NOT NULL",
        (),
    ),
)

# Nenhum nome original de cliente pode sobrar em colunas de texto livre.
_ORIGINAL_NAME_LEAK_SQL = """
SELECT count(*)
FROM _sanitize_original_client_names n
WHERE EXISTS (
    SELECT 1 FROM fiscal_invoices fi
    WHERE strpos(lower(fi.payload), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM appointments a
    WHERE strpos(lower(coalesce(a.client_name, '')), lower(n.name)) > 0
       OR strpos(lower(coalesce(a.notes, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM sales s
    WHERE strpos(lower(coalesce(s.notes, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM sale_items si
    WHERE strpos(lower(coalesce(si.description, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM financial_entries fe
    WHERE strpos(lower(coalesce(fe.description, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM payroll_entries pe
    WHERE strpos(lower(coalesce(pe.description, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM cash_register_sessions crs
    WHERE strpos(lower(coalesce(crs.notes, '')), lower(n.name)) > 0
       OR strpos(lower(coalesce(crs.closing_notes, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM automation_runs ar
    WHERE strpos(lower(coalesce(ar.error, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM tenant_payments tp
    WHERE strpos(lower(coalesce(tp.notes, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM tithe_deliveries td
    WHERE strpos(lower(coalesce(td.note, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM client_credit_usages ccu
    WHERE strpos(lower(coalesce(ccu.note, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM stock_movements sm
    WHERE strpos(lower(coalesce(sm.supplier_name, '')), lower(n.name)) > 0
       OR strpos(lower(coalesce(sm.supplier_tax_id, '')), lower(n.name)) > 0
       OR strpos(lower(coalesce(sm.reason, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM tenant_billing tb
    WHERE strpos(lower(coalesce(tb.blocked_reason, '')), lower(n.name)) > 0
    UNION ALL
    SELECT 1 FROM tenant_settings ts
    WHERE strpos(lower(coalesce(ts.agent_welcome_message, '')), lower(n.name)) > 0
       OR strpos(lower(coalesce(ts.agent_knowledge, '')), lower(n.name)) > 0
       OR strpos(lower(coalesce(ts.agent_cancellation_policy, '')), lower(n.name)) > 0
       OR strpos(lower(coalesce(ts.agent_address_info, '')), lower(n.name)) > 0
       OR strpos(lower(coalesce(ts.agent_upsell, '')), lower(n.name)) > 0
)
"""


def _affected_rows(status: str) -> int:
    try:
        command, count = status.rsplit(" ", 1)
    except ValueError as exc:
        raise SanitizationError(f"status SQL inesperado: {status!r}") from exc
    if command not in {"UPDATE", "DELETE"}:
        raise SanitizationError(f"comando SQL inesperado: {status!r}")
    return int(count)


async def _verify_role_can_bypass_rls(conn: asyncpg.Connection) -> None:
    row = await conn.fetchrow(
        "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
    )
    if row is None or not (bool(row["rolsuper"]) or bool(row["rolbypassrls"])):
        raise SanitizationError(
            "role conectado não ignora RLS (exige owner com rolsuper ou role "
            "com rolbypassrls); abortando para não sanitizar 0 linhas silenciosamente."
        )


async def sanitize(conn: asyncpg.Connection) -> None:
    await _verify_role_can_bypass_rls(conn)
    async with conn.transaction():
        await conn.execute(_CAPTURE_ORIGINAL_CLIENT_NAMES_SQL)
        for operation in _OPERATIONS:
            before = await conn.fetchval(_COUNT_SQL[operation.table])
            if before is None or int(before) < 0:
                raise SanitizationError(f"contagem inválida para {operation.table}")
            status = await conn.execute(operation.sql, *operation.params)
            affected = _affected_rows(status)
            if affected != int(before):
                raise SanitizationError(
                    f"{operation.label}: esperado afetar {before} linha(s), "
                    f"mas o banco reportou {affected} (possível RLS/filtro inesperado)."
                )
            print(f"  {operation.label}: {status}")

        for label, sql, params in _VERIFICATIONS:
            remaining = await conn.fetchval(sql, *params)
            if remaining:
                raise SanitizationError(
                    f"verificação falhou para {label}: {remaining} linha(s) não sanitizada(s)."
                )
        leaked = await conn.fetchval(_ORIGINAL_NAME_LEAK_SQL)
        if leaked:
            raise SanitizationError(
                f"verificação falhou: {leaked} nome(s) original(is) de cliente ainda "
                "aparecem em colunas de texto livre."
            )


async def main() -> None:
    if "--yes" not in sys.argv[1:]:
        print(
            "Isto ANONIMIZA/APAGA dados da base de forma destrutiva.\n"
            "Rode com --yes para confirmar.",
            file=sys.stderr,
        )
        sys.exit(1)

    conn = await asyncpg.connect(_dsn())
    try:
        await sanitize(conn)
    except SanitizationError as exc:
        print(f"ERRO: sanitização abortada e revertida: {exc}", file=sys.stderr)
        sys.exit(4)
    finally:
        await conn.close()

    print("\nSanitização concluída e verificada.")
    print("Login de homologação: qualquer usuário com a senha Major@Homolog123.")
    print(
        "Não sanitizado (residual): valores monetários, datas, ids e o hash de "
        "senha de homologação. Os arquivos do storage NÃO são sanitizados: use "
        "backup --db-only e restore --neutralize (pacotes com storage-snapshot "
        "são rejeitados)."
    )


if __name__ == "__main__":
    asyncio.run(main())
