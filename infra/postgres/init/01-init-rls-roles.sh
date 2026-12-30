#!/usr/bin/env bash
# ==============================================================================
# Major Studio — Inicialização PostgreSQL 16 (Extensões + Role Zero-Leak RLS)
# ==============================================================================
# Executado automaticamente pelo entrypoint oficial do postgres na criação do
# cluster (/docker-entrypoint-initdb.d/01-init-rls-roles.sh).
#
# Por que criar um usuário separado (major_app)?
# O superusuário do container ($POSTGRES_USER) possui BYPASSRLS implícito no
# PostgreSQL. Para garantir a Camada 1 do Zero-Leak (Row-Level Security), a API
# deve conectar com um role NOSUPERUSER e NOBYPASSRLS ($POSTGRES_APP_USER),
# enquanto o $POSTGRES_USER é usado apenas para migrations (Alembic DDL).
# ==============================================================================

set -Eeuo pipefail

APP_USER="${POSTGRES_APP_USER:-major_app}"
APP_PASSWORD="${POSTGRES_APP_PASSWORD:-}"
SYSTEM_USER="${POSTGRES_SYSTEM_USER:-major_system}"

if ! [[ "$APP_USER" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
  echo "ERRO: POSTGRES_APP_USER inválido." >&2
  exit 1
fi
if ! [[ "$SYSTEM_USER" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
  echo "ERRO: POSTGRES_SYSTEM_USER inválido." >&2
  exit 1
fi

if [ -z "$APP_PASSWORD" ]; then
  echo "ERRO: POSTGRES_APP_PASSWORD é obrigatório (não herda POSTGRES_PASSWORD)." >&2
  exit 1
fi

if [ -n "${POSTGRES_PASSWORD:-}" ] && [ "$APP_PASSWORD" = "$POSTGRES_PASSWORD" ]; then
  echo "ERRO: POSTGRES_APP_PASSWORD deve ser diferente de POSTGRES_PASSWORD (owner)." >&2
  exit 1
fi

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  -v app_user="$APP_USER" \
  -v app_password="$APP_PASSWORD" \
  -v db_name="$POSTGRES_DB" \
  -v owner_user="$POSTGRES_USER" <<'EOSQL'
-- 1. Extensões obrigatórias do Major Studio:
--    - uuid-ossp / pgcrypto: geração de UUIDs e criptografia
--    - btree_gist: constraint EXCLUDE USING gist (anti-double-booking na agenda)
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "btree_gist";

-- 2. Padroniza timezone interno do banco em UTC
SELECT format('ALTER DATABASE %I SET timezone TO %L', :'db_name', 'UTC') \gexec

-- 3. Cria ou atualiza o role da aplicação com NOBYPASSRLS e NOSUPERUSER
SELECT CASE
  WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user') THEN
    format(
      'ALTER ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS PASSWORD %L',
      :'app_user', :'app_password'
    )
  ELSE
    format(
      'CREATE ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS PASSWORD %L',
      :'app_user', :'app_password'
    )
END \gexec

-- 4. Permissões mínimas necessárias (DML apenas; DDL fica restrito ao owner/migrations)
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db_name', :'app_user') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'app_user') \gexec
SELECT format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO %I', :'app_user') \gexec
SELECT format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO %I', :'app_user') \gexec

-- 5. Default privileges para todas as tabelas/sequências criadas pelo Alembic ($POSTGRES_USER)
SELECT format(
  'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I',
  :'owner_user', :'app_user'
) \gexec
SELECT format(
  'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO %I',
  :'owner_user', :'app_user'
) \gexec
EOSQL

# Role de sistema: NOLOGIN e sem senha. Existe apenas como owner das funções
# SECURITY DEFINER (migration 0057) usadas pelo console master/workers; o
# runtime nunca conecta com ela. Mantém BYPASSRLS somente para que as funções
# leiam tenants/billing sem contexto RLS, mas sem DML/default privileges.
psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  -v system_user="$SYSTEM_USER" <<'EOSQL'
SELECT CASE
  WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'system_user') THEN
    format(
      'ALTER ROLE %I WITH NOLOGIN PASSWORD NULL NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS',
      :'system_user'
    )
  ELSE
    format(
      'CREATE ROLE %I WITH NOLOGIN PASSWORD NULL NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS',
      :'system_user'
    )
END \gexec

-- Revoga privilégios amplos e default privileges (reexecução em banco
-- existente também remove grants de versões antigas).
SELECT format('REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM %I', :'system_user') \gexec
SELECT format('REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM %I', :'system_user') \gexec
SELECT format('REVOKE ALL PRIVILEGES ON ALL ROUTINES IN SCHEMA public FROM %I', :'system_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM %I', :'system_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %I', :'system_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM %I', :'system_user') \gexec
SELECT format('REVOKE ALL ON SCHEMA public FROM %I', :'system_user') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'system_user') \gexec

-- Somente leitura das 3 tabelas usadas pelas funções system_*, se existirem
-- (ex.: init reexecutado em banco já migrado).
SELECT format('GRANT SELECT ON TABLE public.tenants TO %I', :'system_user')
WHERE to_regclass('public.tenants') IS NOT NULL \gexec
SELECT format('GRANT SELECT ON TABLE public.tenant_billing TO %I', :'system_user')
WHERE to_regclass('public.tenant_billing') IS NOT NULL \gexec
SELECT format('GRANT SELECT ON TABLE public.tenant_payments TO %I', :'system_user')
WHERE to_regclass('public.tenant_payments') IS NOT NULL \gexec
EOSQL
