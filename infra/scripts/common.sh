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
