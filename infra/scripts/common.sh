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
