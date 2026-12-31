#!/usr/bin/env bash
# ==============================================================================
# Major — Backup completo (base + storage + configs) com offsite criptografado
# ==============================================================================
# Modos:
#   --full     (padrão) pg_dump validado + snapshot do storage (anexos dos
#              prontuários) + .env + infra/ no restic offsite criptografado.
#   --db-only  somente pg_dump + .env + infra/ (NÃO inclui anexos/storage),
#              em snapshot separado com tag "<host>-db-only".
#
# 1. pg_dump validado da base (via backup-postgres.sh, retenção local 7d).
# 2. Snapshot do bucket de storage (prontuários/anexos) via rclone sync
#    (somente no modo --full).
# 3. Snapshot restic (criptografado + deduplicado) de dump + storage + .env +
#    infra/ completa (compose, Traefik, SeaweedFS, scripts e init SQL).
# 4. Retenção (7 diários / 4 semanais / 6 mensais) e `restic check` aos domingos.
#
# Uso:
#   sudo -i ./infra/scripts/backup.sh             # --full (base + anexos)
#   sudo -i ./infra/scripts/backup.sh --full
#   sudo -i ./infra/scripts/backup.sh --db-only   # só a base (sem anexos)
#
# Pré-requisitos:
#   - restic e rclone instalados (o bootstrap-server.sh instala).
#   - /root/.restic-env (chmod 600) com RESTIC_REPOSITORY, RESTIC_PASSWORD e
#     credenciais S3 do bucket de backup (veja infra/scripts/restic-env.example).
#
# Variáveis (opcionais, lidas do .env ou sobrescritas via ambiente):
#   RESTIC_ENV_FILE          (padrão: /root/.restic-env)
#   RETENTION_DAYS           (padrão: 7) — retenção local dos dumps
#   BACKUP_HOST_TAG          tag restic (padrão: hostname curto)
#   SKIP_STORAGE_BACKUP      "1" permite backup só da base (dev; produção exige storage)
#   BACKUP_HEALTHCHECK_URL   URL do healthchecks.io (ping start/fail/success)
#   BACKUP_WEBHOOK_ALERT_URL Webhook (Slack/Discord/HTTP) para alerta de falha
# ==============================================================================

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

RESTIC_ENV_FILE="${RESTIC_ENV_FILE:-/root/.restic-env}"

MODE="full"
FULL_SEEN=0
DB_ONLY_SEEN=0
for a in "$@"; do
  case "$a" in
    --full) FULL_SEEN=1; MODE="full" ;;
    --db-only) DB_ONLY_SEEN=1; MODE="db_only" ;;
    -h|--help) sed -n '1,35p' "${BASH_SOURCE[0]}"; exit 0 ;;
    -*) die "opção desconhecida: $a (use --full ou --db-only)" ;;
    *) die "argumento inesperado: $a (use --full ou --db-only)" ;;
  esac
done
if [ "$FULL_SEEN" -eq 1 ] && [ "$DB_ONLY_SEEN" -eq 1 ]; then
  die "escolha apenas uma opção: --full ou --db-only."
fi

require_root
umask 077

[ -f "$RESTIC_ENV_FILE" ] || die "arquivo $RESTIC_ENV_FILE não encontrado (veja infra/scripts/restic-env.example)."
# shellcheck source=/dev/null
source "$RESTIC_ENV_FILE"
[ -n "${RESTIC_REPOSITORY:-}" ] || die "RESTIC_REPOSITORY não definido em $RESTIC_ENV_FILE."
[ -n "${RESTIC_PASSWORD:-}" ] || die "RESTIC_PASSWORD não definido em $RESTIC_ENV_FILE."

require_env_file
cd "$MAJOR_ROOT"

command -v restic >/dev/null 2>&1 || die "restic não instalado (necessário para o backup offsite)."
# Falha cedo se o repositório offsite não estiver inicializado/acessível.
restic snapshots --latest 1 >/dev/null 2>&1 || \
  die "repositório restic inacessível ou não inicializado (rode 'restic init' após preencher $RESTIC_ENV_FILE)."

BACKUP_DIR="${BACKUP_DIR:-$MAJOR_ROOT/backups}"
DUMP_DIR="$BACKUP_DIR/postgres"
STORAGE_SNAPSHOT_DIR="$BACKUP_DIR/storage-snapshot"
HOSTNAME_TAG="${BACKUP_HOST_TAG:-$(hostname -s 2>/dev/null || echo 'major-server')}"
SNAPSHOT_TAG="$HOSTNAME_TAG"
if [ "$MODE" = "db_only" ]; then
  SNAPSHOT_TAG="${HOSTNAME_TAG}-db-only"
fi

HEALTHCHECKS_URL="${BACKUP_HEALTHCHECK_URL:-$(env_get BACKUP_HEALTHCHECK_URL)}"
WEBHOOK_ALERT_URL="${BACKUP_WEBHOOK_ALERT_URL:-$(env_get BACKUP_WEBHOOK_ALERT_URL)}"

healthcheck() {
  local status="$1" msg="${2:-}"
  [ -n "$HEALTHCHECKS_URL" ] || return 0
  command -v curl >/dev/null 2>&1 || return 0
  case "$status" in
    start)   curl -fsSL -m 10 --retry 2 "$HEALTHCHECKS_URL/start" -o /dev/null 2>/dev/null || true ;;
    success) curl -fsSL -m 10 --retry 2 "$HEALTHCHECKS_URL" -o /dev/null 2>/dev/null || true ;;
    fail)    curl -fsSL -m 10 --retry 2 "$HEALTHCHECKS_URL/fail" -d "$msg" -o /dev/null 2>/dev/null || true ;;
  esac
}

notify_failure() {
  local exit_code="$?"
  if [ -n "$WEBHOOK_ALERT_URL" ] && command -v curl >/dev/null 2>&1; then
    curl -fsSL -X POST -H "Content-Type: application/json" \
      -d "{\"content\":\"❌ [Major Backup] Falha (exit ${exit_code}) em ${HOSTNAME_TAG}.\"}" \
      "$WEBHOOK_ALERT_URL" >/dev/null 2>&1 || true
  fi
  healthcheck fail "exit ${exit_code}"
  exit "$exit_code"
}
trap notify_failure ERR

healthcheck start

log "== 1/4 Dump do PostgreSQL =="
BACKUP_DIR="$DUMP_DIR" "$SCRIPT_DIR/backup-postgres.sh"

log "== 2/4 Snapshot do storage (S3/SeaweedFS) =="
INCLUDE_STORAGE=1
STORAGE_PROVIDER="$(env_get STORAGE_PROVIDER)"
STORAGE_BUCKET="$(env_get STORAGE_BUCKET)"
if [ "$MODE" = "db_only" ]; then
  INCLUDE_STORAGE=0
  log "PULADO (--db-only): anexos/storage NÃO fazem parte deste backup."
elif [ "${SKIP_STORAGE_BACKUP:-0}" = "1" ]; then
  INCLUDE_STORAGE=0
  log "AVISO: SKIP_STORAGE_BACKUP=1 — storage não será copiado (use só em dev)."
elif [ "$STORAGE_PROVIDER" = "s3" ] && [ -n "$STORAGE_BUCKET" ]; then
  command -v rclone >/dev/null 2>&1 || die "rclone não instalado (necessário para o backup do storage)."
  rclone_src_env
  install -d -m 700 "$STORAGE_SNAPSHOT_DIR"
  # remove resíduos de execuções antigas antes do sync completo
  rclone sync "src:${STORAGE_BUCKET}" "$STORAGE_SNAPSHOT_DIR/" \
    --transfers 8 --checkers 16
  STORAGE_FILES="$(find "$STORAGE_SNAPSHOT_DIR" -type f | wc -l | tr -d ' ')"
  log "storage sincronizado: $STORAGE_FILES objeto(s), $(du -sh "$STORAGE_SNAPSHOT_DIR" | cut -f1)"
else
  die "storage não configurado (STORAGE_PROVIDER=s3 e STORAGE_BUCKET obrigatórios). Use --db-only para backup só da base ou SKIP_STORAGE_BACKUP=1 apenas em desenvolvimento."
fi

if [ "$INCLUDE_STORAGE" -eq 1 ]; then
  log "== 3/4 Snapshot restic (dump + storage + configurações/segredos) =="
else
  log "== 3/4 Snapshot restic (dump + configurações/segredos; sem storage) =="
fi
RESTIC_TARGETS=()
for p in "$DUMP_DIR" "$MAJOR_ENV_FILE" "$MAJOR_ROOT/infra" "$MAJOR_ROOT/Makefile"; do
  [ -e "$p" ] && RESTIC_TARGETS+=("$p")
done
# No --db-only (ou SKIP_STORAGE_BACKUP=1) nunca inclui storage-snapshot, nem
# resíduos de um backup anterior.
if [ "$INCLUDE_STORAGE" -eq 1 ] && [ -e "$STORAGE_SNAPSHOT_DIR" ]; then
  RESTIC_TARGETS+=("$STORAGE_SNAPSHOT_DIR")
fi
[ "${#RESTIC_TARGETS[@]}" -gt 0 ] || die "nenhum alvo de backup encontrado."
restic backup \
  --tag "$SNAPSHOT_TAG" \
  --exclude 'infra/**/__pycache__' \
  --exclude 'infra/**/*.pyc' \
  --exclude 'infra/traefik/acme.json' \
  "${RESTIC_TARGETS[@]}"

log "== 4/4 Retenção e verificação =="
restic forget --tag "$SNAPSHOT_TAG" --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
if [ "$(date +%u)" -eq 7 ]; then
  restic check
fi
# Confirma que o snapshot desta execução existe no repositório offsite.
restic snapshots --latest 1 --tag "$SNAPSHOT_TAG" >/dev/null || \
  die "snapshot não encontrado no repositório restic após o backup."
# Verificação semanal da legibilidade de dados (amostragem de 5%).
if [ "$(date +%u)" -eq 7 ]; then
  restic check --read-data-subset=5%
fi

healthcheck success
log "Backup concluído com sucesso."
