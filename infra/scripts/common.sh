#!/usr/bin/env bash
# ==============================================================================
# Funções compartilhadas pelos scripts de infraestrutura do Major
# ==============================================================================
# Uso: source "$(dirname "$0")/common.sh"

set -Eeuo pipefail

MAJOR_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MAJOR_ENV_FILE="${MAJOR_ENV_FILE:-$MAJOR_ROOT/.env}"

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >&2
}

die() {
  log "ERRO: $*"
  exit 1
}

require_root() {
  [ "$(id -u)" -eq 0 ] || die "execute como root (sudo)."
}

require_env_file() {
  [ -f "$MAJOR_ENV_FILE" ] || die "arquivo .env não encontrado em $MAJOR_ENV_FILE (rode o bootstrap-server.sh)."
  local perms
  perms="$(stat -c '%a' "$MAJOR_ENV_FILE")"
  case "$perms" in
    600|400) ;;
    *) log "AVISO: $MAJOR_ENV_FILE com permissões $perms (recomendado: 600)." ;;
  esac
}

# Lê o valor de uma variável do .env (primeira ocorrência), sem exportar segredos
# e sem interpretar o arquivo como shell. Remove aspas simples/duplas que envolvam
# o valor. Devolve vazio se a variável não existir.
env_get() {
  local key="$1" line val
  line="$(grep -E "^${key}=" "$MAJOR_ENV_FILE" 2>/dev/null | tail -n1 || true)"
  val="${line#*=}"
  case "$val" in
    \"*\"|\'*\') val="${val#?}"; val="${val%?}" ;;
  esac
  printf '%s' "$val"
}

# Lê um valor de MANIFEST.txt (formato chave=valor) sem executar o conteúdo.
manifest_get() {
  local file="$1" key="$2" line val
  line="$(grep -E "^${key}=" "$file" 2>/dev/null | tail -n1 || true)"
  val="${line#*=}"
  printf '%s' "$val"
}

# Resolve e valida o dump declarado em MANIFEST.txt (formato 1):
# arquivo regular no mesmo diretório do manifesto, sem symlink/path traversal,
# com SHA-256 e tamanho exatos. Imprime o caminho validado.
resolve_manifest_dump() {
  local manifest="$1"
  [ -f "$manifest" ] || die "MANIFEST.txt não encontrado: $manifest"
  [ ! -L "$manifest" ] || die "MANIFEST.txt não pode ser symlink."
  local manifest_dir format dump_file dump_sha dump_bytes resolved
  manifest_dir="$(cd "$(dirname "$manifest")" && pwd)"
  format="$(manifest_get "$manifest" format)"
  dump_file="$(manifest_get "$manifest" dump_file)"
  dump_sha="$(manifest_get "$manifest" dump_sha256)"
  dump_bytes="$(manifest_get "$manifest" dump_bytes)"

  [ "$format" = "1" ] || die "MANIFEST.txt com formato inválido."
  [[ "$dump_file" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*\.dump$ ]] \
    || die "dump_file inválido no MANIFEST.txt."
  [[ "$dump_sha" =~ ^[0-9a-f]{64}$ ]] \
    || die "dump_sha256 inválido no MANIFEST.txt."
  [[ "$dump_bytes" =~ ^[0-9]+$ ]] && [ "$dump_bytes" -gt 0 ] \
    || die "dump_bytes inválido no MANIFEST.txt."

  resolved="$manifest_dir/$dump_file"
  [ -f "$resolved" ] && [ ! -L "$resolved" ] \
    || die "dump declarado não encontrado ou não é arquivo regular: $dump_file"
  [ "$(dirname "$resolved")" = "$manifest_dir" ] \
    || die "dump fora do diretório do MANIFEST.txt."
  [ "$(stat -c %s "$resolved")" = "$dump_bytes" ] \
    || die "tamanho do dump diverge do MANIFEST.txt."
  [ "$(sha256sum "$resolved" | awk '{print $1}')" = "$dump_sha" ] \
    || die "SHA-256 do dump diverge do MANIFEST.txt."
  printf '%s\n' "$resolved"
}

# Verifica SHA-256 de um arquivo regular contra um hex de 64 caracteres.
verify_file_sha256() {
  local file="$1" expected="${2:-}" label="${3:-arquivo}" actual expected_lc
  [ -f "$file" ] && [ ! -L "$file" ] || die "$label não é arquivo regular: $file"
  expected_lc="$(printf '%s' "$expected" | tr '[:upper:]' '[:lower:]')"
  [[ "$expected_lc" =~ ^[0-9a-f]{64}$ ]] || die "checksum SHA-256 inválido para $label."
  actual="$(sha256sum "$file" | awk '{print $1}')"
  [ "$actual" = "$expected_lc" ] \
    || die "SHA-256 do $label diverge (esperado=$expected_lc, obtido=$actual)."
}

# Exige e verifica o checksum SHA-256 de um pacote .tar antes de extrair.
# Aceita --sha256=<hex> explícito ou um arquivo <pacote>.sha256 confiável.
verify_package_checksum() {
  local archive="$1" expected="${2:-}" sidecar="${1}.sha256"
  [ -f "$archive" ] && [ ! -L "$archive" ] || die "pacote não é arquivo regular: $archive"
  if [ -z "$expected" ]; then
    if [ -f "$sidecar" ] && [ ! -L "$sidecar" ]; then
      read -r expected _ < "$sidecar" || true
    else
      die "checksum SHA-256 do pacote obrigatório: informe --sha256=<hex> ou forneça ${sidecar}."
    fi
  fi
  verify_file_sha256 "$archive" "$expected" "pacote $archive"
}

# Valida membros de um pacote de backup ANTES de extrair (sem symlinks/hardlinks,
# sem caminhos absolutos ou '..', apenas MANIFEST.txt, major-*.dump e
# storage-snapshot/...).
validate_backup_tar() {
  local tar_file="$1" verbose names line type name rel part
  [ -f "$tar_file" ] && [ ! -L "$tar_file" ] || die "pacote não é arquivo regular: $tar_file"
  verbose="$(tar -tvf "$tar_file" 2>/dev/null)" || die "pacote tar inválido ou corrompido."
  names="$(tar -tf "$tar_file" 2>/dev/null)" || die "pacote tar inválido ou corrompido."
  [ -n "$names" ] || die "pacote tar vazio."

  while IFS= read -r line; do
    [ -n "$line" ] || continue
    type="${line:0:1}"
    case "$type" in
      -|d) ;;
      *) die "pacote contém membro não permitido (tipo '$type'): $line" ;;
    esac
  done <<< "$verbose"

  while IFS= read -r name; do
    [ -n "$name" ] || continue
    rel="$name"
    while [[ "$rel" == ./* ]]; do rel="${rel#./}"; done
    if [ -z "$rel" ] || [ "$rel" = "." ]; then continue; fi
    [[ "$rel" == /* ]] && die "caminho absoluto não permitido no pacote: $name"
    local parts=()
    IFS='/' read -r -a parts <<< "$rel"
    for part in "${parts[@]}"; do
      case "$part" in
        ''|'.'|'..') die "caminho inválido no pacote: $name" ;;
      esac
    done
    case "$rel" in
      MANIFEST.txt|major-*.dump|storage-snapshot|storage-snapshot/*) ;;
      *) die "entrada inesperada no pacote: $name" ;;
    esac
  done <<< "$names"
}

# Verifica integridade de um dump PostgreSQL solto (backup-postgres.sh):
# usa --sha256=<hex>, <dump>.sha256 ou MANIFEST.txt do mesmo diretório.
verify_dump_checksum() {
  local dump="$1" expected="${2:-}" dir base sidecar manifest md mb
  [ -f "$dump" ] && [ ! -L "$dump" ] || die "dump não é arquivo regular: $dump"
  dir="$(cd "$(dirname "$dump")" && pwd)"
  base="$(basename "$dump")"
  sidecar="${dump}.sha256"
  manifest="$dir/MANIFEST.txt"
  if [ -z "$expected" ]; then
    if [ -f "$sidecar" ] && [ ! -L "$sidecar" ]; then
      read -r expected _ < "$sidecar" || true
    elif [ -f "$manifest" ]; then
      md="$(manifest_get "$manifest" dump_file)"
      if [ "$md" = "$base" ]; then
        resolve_manifest_dump "$manifest" >/dev/null
        return 0
      fi
      die "checksum SHA-256 obrigatório para $base (MANIFEST.txt aponta para '$md'; forneça ${sidecar} ou --sha256=...)."
    else
      die "checksum SHA-256 obrigatório para $base (forneça ${sidecar} ou --sha256=...)."
    fi
  fi
  verify_file_sha256 "$dump" "$expected" "dump $base"
  if [ -f "$manifest" ]; then
    md="$(manifest_get "$manifest" dump_file)"
    if [ "$md" = "$base" ]; then
      mb="$(manifest_get "$manifest" dump_bytes)"
      [ "$(stat -c %s "$dump")" = "$mb" ] || die "tamanho do dump diverge do MANIFEST.txt."
    fi
  fi
}

# Reaplica grants/revokes após restore (pg_restore --no-owner redefine ACLs e
# owners): garante DML para app, audit_logs imutável, funções restritas e role
# de sistema NOLOGIN/sem senha apenas como owner/leitura das 3 tabelas.
reapply_restore_privileges() {
  log "Reaplicando ACLs pós-restore (app/system, audit_logs e funções)..."
  compose exec -T postgres sh -c '
    exec psql -v ON_ERROR_STOP=1 \
      -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
      -v owner_user="$POSTGRES_USER" \
      -v db_name="$POSTGRES_DB" \
      -v app_user="${POSTGRES_APP_USER:-major_app}" \
      -v system_user="${POSTGRES_SYSTEM_USER:-major_system}"
  ' <<'EOSQL'
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db_name', :'app_user') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'app_user') \gexec
SELECT format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO %I', :'app_user') \gexec
SELECT format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO %I', :'app_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I', :'owner_user', :'app_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO %I', :'owner_user', :'app_user') \gexec
-- Role de sistema: sem login/senha, sem privilégios amplos/defaults.
SELECT format('ALTER ROLE %I WITH NOLOGIN PASSWORD NULL NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS', :'system_user') \gexec
SELECT format('REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM %I', :'system_user') \gexec
SELECT format('REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM %I', :'system_user') \gexec
SELECT format('REVOKE ALL PRIVILEGES ON ALL ROUTINES IN SCHEMA public FROM %I', :'system_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM %I', :'system_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %I', :'system_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM %I', :'system_user') \gexec
SELECT format('REVOKE ALL ON SCHEMA public FROM %I', :'system_user') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'system_user') \gexec
SELECT format('GRANT SELECT ON TABLE public.tenants TO %I', :'system_user')
  WHERE to_regclass('public.tenants') IS NOT NULL \gexec
SELECT format('GRANT SELECT ON TABLE public.tenant_billing TO %I', :'system_user')
  WHERE to_regclass('public.tenant_billing') IS NOT NULL \gexec
SELECT format('GRANT SELECT ON TABLE public.tenant_payments TO %I', :'system_user')
  WHERE to_regclass('public.tenant_payments') IS NOT NULL \gexec
SELECT format('REVOKE UPDATE, DELETE ON TABLE public.audit_logs FROM %I', :'app_user')
  WHERE to_regclass('public.audit_logs') IS NOT NULL \gexec
SELECT format('REVOKE UPDATE, DELETE ON TABLE public.audit_logs FROM %I', :'system_user')
  WHERE to_regclass('public.audit_logs') IS NOT NULL \gexec
SELECT 'REVOKE ALL ON FUNCTION public.resolve_tenant_id_by_slug(text) FROM PUBLIC'
  WHERE to_regprocedure('public.resolve_tenant_id_by_slug(text)') IS NOT NULL \gexec
SELECT format('GRANT EXECUTE ON FUNCTION public.resolve_tenant_id_by_slug(text) TO %I', :'app_user')
  WHERE to_regprocedure('public.resolve_tenant_id_by_slug(text)') IS NOT NULL \gexec
SELECT 'REVOKE ALL ON FUNCTION public.resolve_tenant_id_by_whatsapp_phone(text) FROM PUBLIC'
  WHERE to_regprocedure('public.resolve_tenant_id_by_whatsapp_phone(text)') IS NOT NULL \gexec
SELECT format('GRANT EXECUTE ON FUNCTION public.resolve_tenant_id_by_whatsapp_phone(text) TO %I', :'app_user')
  WHERE to_regprocedure('public.resolve_tenant_id_by_whatsapp_phone(text)') IS NOT NULL \gexec
SELECT 'REVOKE ALL ON FUNCTION public.resolve_tenant_id_by_slug_for_auth(text) FROM PUBLIC'
  WHERE to_regprocedure('public.resolve_tenant_id_by_slug_for_auth(text)') IS NOT NULL \gexec
SELECT format('GRANT EXECUTE ON FUNCTION public.resolve_tenant_id_by_slug_for_auth(text) TO %I', :'app_user')
  WHERE to_regprocedure('public.resolve_tenant_id_by_slug_for_auth(text)') IS NOT NULL \gexec
SELECT 'REVOKE ALL ON FUNCTION public.waba_has_other_connected_whatsapp_account(text, uuid) FROM PUBLIC'
  WHERE to_regprocedure('public.waba_has_other_connected_whatsapp_account(text, uuid)') IS NOT NULL \gexec
SELECT format('GRANT EXECUTE ON FUNCTION public.waba_has_other_connected_whatsapp_account(text, uuid) TO %I', :'app_user')
  WHERE to_regprocedure('public.waba_has_other_connected_whatsapp_account(text, uuid)') IS NOT NULL \gexec
SELECT format('ALTER FUNCTION public.system_list_tenants() OWNER TO %I', :'system_user')
  WHERE to_regprocedure('public.system_list_tenants()') IS NOT NULL \gexec
SELECT 'REVOKE ALL ON FUNCTION public.system_list_tenants() FROM PUBLIC'
  WHERE to_regprocedure('public.system_list_tenants()') IS NOT NULL \gexec
SELECT format('GRANT EXECUTE ON FUNCTION public.system_list_tenants() TO %I', :'app_user')
  WHERE to_regprocedure('public.system_list_tenants()') IS NOT NULL \gexec
SELECT format('ALTER FUNCTION public.system_list_tenant_billing() OWNER TO %I', :'system_user')
  WHERE to_regprocedure('public.system_list_tenant_billing()') IS NOT NULL \gexec
SELECT 'REVOKE ALL ON FUNCTION public.system_list_tenant_billing() FROM PUBLIC'
  WHERE to_regprocedure('public.system_list_tenant_billing()') IS NOT NULL \gexec
SELECT format('GRANT EXECUTE ON FUNCTION public.system_list_tenant_billing() TO %I', :'app_user')
  WHERE to_regprocedure('public.system_list_tenant_billing()') IS NOT NULL \gexec
SELECT format('ALTER FUNCTION public.system_list_tenant_payments() OWNER TO %I', :'system_user')
  WHERE to_regprocedure('public.system_list_tenant_payments()') IS NOT NULL \gexec
SELECT 'REVOKE ALL ON FUNCTION public.system_list_tenant_payments() FROM PUBLIC'
  WHERE to_regprocedure('public.system_list_tenant_payments()') IS NOT NULL \gexec
SELECT format('GRANT EXECUTE ON FUNCTION public.system_list_tenant_payments() TO %I', :'app_user')
  WHERE to_regprocedure('public.system_list_tenant_payments()') IS NOT NULL \gexec
SELECT format('ALTER FUNCTION public.system_active_tenants_for_workers() OWNER TO %I', :'system_user')
  WHERE to_regprocedure('public.system_active_tenants_for_workers()') IS NOT NULL \gexec
SELECT 'REVOKE ALL ON FUNCTION public.system_active_tenants_for_workers() FROM PUBLIC'
  WHERE to_regprocedure('public.system_active_tenants_for_workers()') IS NOT NULL \gexec
SELECT format('GRANT EXECUTE ON FUNCTION public.system_active_tenants_for_workers() TO %I', :'app_user')
  WHERE to_regprocedure('public.system_active_tenants_for_workers()') IS NOT NULL \gexec
SELECT format('ALTER FUNCTION public.system_billing_due_tenant_ids() OWNER TO %I', :'system_user')
  WHERE to_regprocedure('public.system_billing_due_tenant_ids()') IS NOT NULL \gexec
SELECT 'REVOKE ALL ON FUNCTION public.system_billing_due_tenant_ids() FROM PUBLIC'
  WHERE to_regprocedure('public.system_billing_due_tenant_ids()') IS NOT NULL \gexec
SELECT format('GRANT EXECUTE ON FUNCTION public.system_billing_due_tenant_ids() TO %I', :'app_user')
  WHERE to_regprocedure('public.system_billing_due_tenant_ids()') IS NOT NULL \gexec
EOSQL
}

# Configura o remote rclone "src" a partir das variáveis STORAGE_* do .env.
# Use com: rclone sync "src:${STORAGE_BUCKET}" <destino>. Valide antes que
# STORAGE_PROVIDER=s3 e STORAGE_BUCKET não são vazios.
#
# Os scripts de backup/restore rodam no HOST (fora do Docker). Quando
# STORAGE_ENDPOINT aponta para o hostname interno do Docker ("seaweedfs", ex.:
# http://seaweedfs:8333), ele é reescrito para http://127.0.0.1:8333 — endereço
# loopback publicado pelo serviço SeaweedFS exclusivamente para o backup do host.
# STORAGE_BACKUP_ENDPOINT (opcional) sobrescreve esse endpoint. Endpoints S3
# externos são usados diretamente, sem reescrita.
rclone_src_env() {
  local key secret endpoint backup_endpoint region
  export RCLONE_CONFIG_SRC_TYPE=s3
  key="$(env_get STORAGE_ACCESS_KEY_ID)"
  secret="$(env_get STORAGE_SECRET_ACCESS_KEY)"
  backup_endpoint="$(env_get STORAGE_BACKUP_ENDPOINT)"
  if [ -n "$backup_endpoint" ]; then
    endpoint="$backup_endpoint"
  else
    endpoint="$(env_get STORAGE_ENDPOINT)"
    case "$endpoint" in
      http://seaweedfs|http://seaweedfs/*|http://seaweedfs:*)
        endpoint="http://127.0.0.1${endpoint#http://seaweedfs}"
        ;;
      https://seaweedfs|https://seaweedfs/*|https://seaweedfs:*)
        endpoint="https://127.0.0.1${endpoint#https://seaweedfs}"
        ;;
    esac
  fi
  region="$(env_get STORAGE_REGION)"
  [ -n "$key" ] && export RCLONE_CONFIG_SRC_ACCESS_KEY_ID="$key"
  [ -n "$secret" ] && export RCLONE_CONFIG_SRC_SECRET_ACCESS_KEY="$secret"
  [ -n "$endpoint" ] && export RCLONE_CONFIG_SRC_ENDPOINT="$endpoint"
  [ -n "$region" ] && export RCLONE_CONFIG_SRC_REGION="$region"
  # Endpoint S3 self-hosted (SeaweedFS/MinIO) e IPs locais usam path-style.
  export RCLONE_CONFIG_SRC_FORCE_PATH_STYLE=true
}

# Monta os argumentos de compose a partir de COMPOSE_FILES (separado por ':').
# Padrão: infra/compose/docker-compose.prod.yml
compose_args() {
  local files="${COMPOSE_FILES:-infra/compose/docker-compose.prod.yml}"
  local parts=() f
  IFS=':' read -r -a parts <<< "$files"
  for f in "${parts[@]}"; do
    [[ "$f" = /* ]] || f="$MAJOR_ROOT/$f"
    printf '%s\n' -f "$f"
  done
}

compose() {
  local args=()
  while IFS= read -r token; do
    args+=("$token")
  done < <(compose_args)

  docker compose --env-file "$MAJOR_ENV_FILE" "${args[@]}" "$@"
}
