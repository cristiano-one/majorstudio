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
SYSTEM_PASSWORD="${POSTGRES_SYSTEM_PASSWORD:-}"

if [ -z "$APP_PASSWORD" ]; then
  echo "ERRO: POSTGRES_APP_PASSWORD é obrigatório (não herda POSTGRES_PASSWORD)." >&2
  exit 1
fi

if [ -n "${POSTGRES_PASSWORD:-}" ] && [ "$APP_PASSWORD" = "$POSTGRES_PASSWORD" ]; then
  echo "ERRO: POSTGRES_APP_PASSWORD deve ser diferente de POSTGRES_PASSWORD (owner)." >&2
  exit 1
fi

if [ -n "$SYSTEM_PASSWORD" ]; then
  if [ -n "${POSTGRES_PASSWORD:-}" ] && [ "$SYSTEM_PASSWORD" = "$POSTGRES_PASSWORD" ]; then
    echo "ERRO: POSTGRES_SYSTEM_PASSWORD deve ser diferente de POSTGRES_PASSWORD (owner)." >&2
    exit 1
  fi
  if [ "$SYSTEM_PASSWORD" = "$APP_PASSWORD" ]; then
    echo "ERRO: POSTGRES_SYSTEM_PASSWORD deve ser diferente de POSTGRES_APP_PASSWORD." >&2
    exit 1
  fi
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

# Role dedicada ao console master/workers (cross-tenant, sem DDL/superuser).
# É opcional para compatibilidade com ambientes de teste/dev antigos; em
# produção o compose exige POSTGRES_SYSTEM_PASSWORD.
if [ -n "$SYSTEM_PASSWORD" ]; then
  psql -v ON_ERROR_STOP=1 \
    --username "$POSTGRES_USER" \
    --dbname "$POSTGRES_DB" \
    -v system_user="$SYSTEM_USER" \
    -v system_password="$SYSTEM_PASSWORD" \
    -v db_name="$POSTGRES_DB" \
    -v owner_user="$POSTGRES_USER" <<'EOSQL'
-- Role de sistema: NOSUPERUSER/NOINHERIT, sem DDL, com BYPASSRLS apenas para
-- rotas /sistema e enumeracao de tenants pelos workers. Os grants são
-- restritos pela migration 0056 (tenants/tenant_billing/tenant_payments/
-- audit_logs); aqui só conectamos e damos USAGE no schema. Em banco existente
-- (re-execução do init após migrations), aplicamos o conjunto restrito se as
-- tabelas já existirem.
SELECT CASE
  WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'system_user') THEN
    format(
      'ALTER ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS PASSWORD %L',
      :'system_user', :'system_password'
    )
  ELSE
    format(
      'CREATE ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS PASSWORD %L',
      :'system_user', :'system_password'
    )
END \gexec

SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db_name', :'system_user') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'system_user') \gexec
SELECT format('GRANT SELECT, UPDATE ON TABLE public.tenants TO %I', :'system_user')
WHERE to_regclass('public.tenants') IS NOT NULL \gexec
SELECT format('GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.tenant_billing TO %I', :'system_user')
WHERE to_regclass('public.tenant_billing') IS NOT NULL \gexec
SELECT format('GRANT SELECT, INSERT ON TABLE public.tenant_payments TO %I', :'system_user')
WHERE to_regclass('public.tenant_payments') IS NOT NULL \gexec
SELECT format('GRANT SELECT, INSERT ON TABLE public.audit_logs TO %I', :'system_user')
WHERE to_regclass('public.audit_logs') IS NOT NULL \gexec
EOSQL
else
  echo "AVISO: POSTGRES_SYSTEM_PASSWORD ausente; role $SYSTEM_USER não criada (permitido apenas em dev/testes)." >&2
fi
