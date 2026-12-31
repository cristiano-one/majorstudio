#!/usr/bin/env bash
# ==============================================================================
# Major — Teste de restore (valida o backup sem tocar em produção)
# ==============================================================================
# Baixa o último dump do restic, restaura num PostgreSQL efêmero e valida
# contagens mínimas. Agenda sugerida (1º domingo do mês, servidor):
#
#   5 4 1-7 * *  [ "$(date +\%u)" = 7 ] && /opt/major-studio/infra/scripts/test-restore.sh \
#                   >> /var/log/major-test-restore.log 2>&1
#
# O guard %u = 7 fica no COMANDO (não nos campos do cron): dia-do-mês e
# dia-da-semana restritos ao mesmo tempo são OR, não AND no cron.
#
# Uso:
#   sudo -i ./infra/scripts/test-restore.sh
#   sudo RESTORE_TAG=host-antigo ./infra/scripts/test-restore.sh
#     (ao validar no servidor novo um backup gerado no servidor antigo)
# ==============================================================================

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

RESTIC_ENV_FILE="${RESTIC_ENV_FILE:-/root/.restic-env}"
CONTAINER="major-restore-test"
HOSTNAME_TAG="$(hostname -s 2>/dev/null || echo 'major-server')"
RESTORE_TAG="${RESTORE_TAG:-$HOSTNAME_TAG}"

require_root
require_env_file

[ -f "$RESTIC_ENV_FILE" ] || die "arquivo $RESTIC_ENV_FILE não encontrado (veja infra/scripts/restic-env.example)."
# shellcheck source=/dev/null
source "$RESTIC_ENV_FILE"
[ -n "${RESTIC_REPOSITORY:-}" ] || die "RESTIC_REPOSITORY não definido em $RESTIC_ENV_FILE."

WEBHOOK_ALERT_URL="${BACKUP_WEBHOOK_ALERT_URL:-$(env_get BACKUP_WEBHOOK_ALERT_URL)}"

WORK_DIR="$(mktemp -d)"
cleanup() {
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT

notify() {
  log "$1"
  if [ -n "$WEBHOOK_ALERT_URL" ] && command -v curl >/dev/null 2>&1; then
    curl -fsSL -X POST -H "Content-Type: application/json" \
      -d "{\"content\":\"$1\"}" "$WEBHOOK_ALERT_URL" >/dev/null 2>&1 || true
  fi
}

fail() {
  notify "❌ TESTE DE RESTORE FALHOU ($HOSTNAME_TAG): $1"
  exit 1
}

log "== 1/5 Localizando e conferindo o conteúdo do último snapshot ($RESTORE_TAG) =="
SNAPSHOT_LIST="$(restic ls latest --tag "$RESTORE_TAG" 2>/dev/null || true)"
[ -n "$SNAPSHOT_LIST" ] || fail "snapshot não encontrado para a tag $RESTORE_TAG."
DUMP_PATH="$(printf '%s\n' "$SNAPSHOT_LIST" \
  | grep -E '/backups/postgres/major-[0-9]{8}-[0-9]{6}\.dump$' | head -n1)"
[ -n "$DUMP_PATH" ] || fail "dump PostgreSQL não encontrado no último snapshot de $RESTORE_TAG."
printf '%s\n' "$SNAPSHOT_LIST" | grep -qE '(^|/)\.env$' \
  || fail ".env não encontrado no snapshot (backup incompleto)."
printf '%s\n' "$SNAPSHOT_LIST" | grep -qE '/infra(/|$)' \
  || fail "diretório infra/ não encontrado no snapshot (backup incompleto)."
STORAGE_PROVIDER="$(env_get STORAGE_PROVIDER)"
STORAGE_BUCKET="$(env_get STORAGE_BUCKET)"
STORAGE_CONFIGURED=0
if [ "$STORAGE_PROVIDER" = "s3" ] && [ -n "$STORAGE_BUCKET" ]; then
  STORAGE_CONFIGURED=1
  printf '%s\n' "$SNAPSHOT_LIST" | grep -qE '/backups/storage-snapshot/?$' \
    || fail "snapshot de storage não encontrado (snapshot --db-only ou backup incompleto)."
fi
STORAGE_FILES="$(printf '%s\n' "$SNAPSHOT_LIST" | grep -cE '/backups/storage-snapshot/.+' || true)"

log "== 2/5 Baixando $DUMP_PATH =="
restic dump latest --tag "$RESTORE_TAG" "$DUMP_PATH" > "$WORK_DIR/major.dump" \
  || fail "restic dump"
[ -s "$WORK_DIR/major.dump" ] || fail "dump vazio."

log "== 3/5 Restaurando em PostgreSQL efêmero =="
docker run -d --name "$CONTAINER" -e POSTGRES_PASSWORD=test postgres:16-alpine >/dev/null
for _ in $(seq 1 30); do
  docker exec "$CONTAINER" pg_isready -U postgres >/dev/null 2>&1 && break
  sleep 2
done
docker exec "$CONTAINER" pg_isready -U postgres >/dev/null || fail "PG efêmero não subiu."

docker exec "$CONTAINER" createdb -U postgres major
docker exec -i "$CONTAINER" pg_restore -U postgres -d major --no-owner \
  < "$WORK_DIR/major.dump" || fail "pg_restore retornou erro"

log "== 4/5 Validando contagens =="
TENANTS="$(docker exec "$CONTAINER" psql -U postgres -d major -tAc "SELECT count(*) FROM tenants;" | tr -dc '0-9')"
USERS="$(docker exec "$CONTAINER" psql -U postgres -d major -tAc "SELECT count(*) FROM users;" | tr -dc '0-9')"
CLIENTS="$(docker exec "$CONTAINER" psql -U postgres -d major -tAc "SELECT count(*) FROM clients;" | tr -dc '0-9')"
ATTACHMENTS="$(docker exec "$CONTAINER" psql -U postgres -d major -tAc "SELECT count(*) FROM medical_record_attachments;" | tr -dc '0-9')"

[ "${TENANTS:-0}" -gt 0 ] || fail "tenants vazio ($TENANTS)"
[ "${USERS:-0}" -gt 0 ] || fail "users vazio ($USERS)"
if [ "$STORAGE_CONFIGURED" -eq 1 ] && [ "${ATTACHMENTS:-0}" -gt 0 ] && [ "${STORAGE_FILES:-0}" -eq 0 ]; then
  fail "base tem $ATTACHMENTS anexo(s), mas o storage-snapshot do snapshot não contém arquivos (anexos ausentes)."
fi

log "== 5/5 Verificação concluída =="
notify "✅ Teste de restore OK ($HOSTNAME_TAG/$RESTORE_TAG): $TENANTS tenants, $USERS users, ${CLIENTS:-0} clients, ${ATTACHMENTS:-0} anexos (${STORAGE_FILES:-0} arquivo(s) no snapshot)."
