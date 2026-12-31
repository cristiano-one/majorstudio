#!/usr/bin/env bash
# ==============================================================================
# Major — Restaura um pacote .tar (backup-package.sh) no servidor
# ==============================================================================
# ATENÇÃO: substitui os dados atuais da base e (opcionalmente) do storage.
# É o lado SERVIDOR do restore-from-local.sh. Pode ser usado sozinho:
#
#   ./infra/scripts/restore-package.sh backups/local/major-<ts>.tar
#   ./infra/scripts/restore-package.sh <arquivo.tar> --yes
#   ./infra/scripts/restore-package.sh <pacote-db-only.tar> --neutralize
#
# Exige checksum SHA-256 do pacote (sidecar <arquivo>.sha256 ou --sha256=<hex>),
# valida membros antes de extrair e rejeita --neutralize com storage-snapshot
# (use pacote gerado com backup-package.sh --db-only).
#
# Opções:
#   --yes             não pede confirmação interativa
#   --neutralize      roda sanitize-db.py (exige pacote --db-only)
#   --no-safety-dump  não faz o dump de segurança antes de dropar
#   --sha256=<hex>    checksum SHA-256 esperado do pacote .tar
#
# Antes de dropar, faz um dump de segurança do estado atual em backups/pre-restore/.
# ==============================================================================

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

require_env_file
cd "$MAJOR_ROOT"

BACKUP_DIR="${BACKUP_DIR:-$MAJOR_ROOT/backups}"
install -d -m 700 "$BACKUP_DIR"
TAR_FILE=""
TAR_SHA256=""
ASSUME_YES=0
NEUTRALIZE=0
SAFETY_DUMP=1

for a in "$@"; do
  case "$a" in
    --yes|-y) ASSUME_YES=1 ;;
    --neutralize) NEUTRALIZE=1 ;;
    --no-safety-dump) SAFETY_DUMP=0 ;;
    --sha256=*) TAR_SHA256="${a#*=}" ;;
    -*) die "opção desconhecida: $a (use --yes, --neutralize, --no-safety-dump ou --sha256=<hex>)" ;;
    *) TAR_FILE="$a" ;;
  esac
done

[ -n "$TAR_FILE" ] || die "informe o arquivo .tar (gerado por backup-package.sh)."
[ -f "$TAR_FILE" ] || die "arquivo não encontrado: $TAR_FILE"
umask 077
verify_package_checksum "$TAR_FILE" "$TAR_SHA256"
validate_backup_tar "$TAR_FILE"
tar -tf "$TAR_FILE" 2>/dev/null | grep -qE '(^|/)MANIFEST\.txt$' \
  || die "o pacote não contém MANIFEST.txt."

DB_NAME="$(env_get POSTGRES_DB)"
DB_USER="$(env_get POSTGRES_USER)"
case "$DB_NAME" in ''|*[!A-Za-z0-9_]*) die "POSTGRES_DB inválido no .env: '$DB_NAME'" ;; esac
case "$DB_USER" in ''|*[!A-Za-z0-9_]*) die "POSTGRES_USER inválido no .env: '$DB_USER'" ;; esac

RESTORE_DIR="$(mktemp -d "$BACKUP_DIR/restore-package.XXXXXX")"
chmod 700 "$RESTORE_DIR"
SAFETY=""

on_exit() {
  local rc=$?
  rm -rf "$RESTORE_DIR"
  if [ "$rc" -ne 0 ]; then
    cat >&2 <<EOF

*** RESTAURAÇÃO INTERROMPIDA (exit $rc) — os serviços de aplicação podem estar parados. ***
Recupere, em ordem de preferência:
  restaurar o estado anterior : $0 ${SAFETY:-<dump de segurança>} --yes
  subir os serviços           : docker compose -f infra/compose/docker-compose.prod.yml up -d
EOF
  fi
  exit "$rc"
}
trap on_exit EXIT

log "== 1/7 Extraindo pacote =="
tar -xf "$TAR_FILE" -C "$RESTORE_DIR" --no-same-owner --no-same-permissions
MANIFEST_FILE="$RESTORE_DIR/MANIFEST.txt"
[ -f "$MANIFEST_FILE" ] || die "MANIFEST.txt não encontrado dentro do pacote."
DUMP_FILE="$(resolve_manifest_dump "$MANIFEST_FILE")"
STORAGE_SRC="$(find "$RESTORE_DIR" -type d -name 'storage-snapshot' | head -n1)"

# Rejeita conteúdo extra inesperado mesmo depois de validar os membros do tar.
while IFS= read -r entry; do
  case "$entry" in
    MANIFEST.txt|"$(basename "$DUMP_FILE")"|storage-snapshot) ;;
    *) die "entrada inesperada no pacote extraído: $entry" ;;
  esac
done < <(find "$RESTORE_DIR" -mindepth 1 -maxdepth 1 -printf '%f\n')
if [ -e "$RESTORE_DIR/storage-snapshot" ] && [ ! -d "$RESTORE_DIR/storage-snapshot" ]; then
  die "storage-snapshot no pacote não é um diretório."
fi

if [ "$NEUTRALIZE" -eq 1 ] && [ -n "$STORAGE_SRC" ]; then
  die "pacote contém storage-snapshot; --neutralize exige pacote gerado com --db-only (o storage não é sanitizado)."
fi

# Valida o storage ANTES de qualquer operação destrutiva: pacote integral
# (com storage-snapshot) não pode ser restaurado sem restaurar os anexos.
STORAGE_PROVIDER="$(env_get STORAGE_PROVIDER)"
STORAGE_BUCKET="$(env_get STORAGE_BUCKET)"
if [ -n "$STORAGE_SRC" ]; then
  if [ "$STORAGE_PROVIDER" != "s3" ] || [ -z "$STORAGE_BUCKET" ]; then
    die "pacote contém storage-snapshot (anexos), mas o storage não está configurado (STORAGE_PROVIDER=s3 e STORAGE_BUCKET obrigatórios)."
  fi
  command -v rclone >/dev/null 2>&1 || die "rclone não instalado (necessário para restaurar o storage)."
fi

if [ "$ASSUME_YES" -ne 1 ]; then
  printf 'Isso substituirá os dados atuais da base%s. Digite "RESTAURAR" para continuar: ' \
    "$( [ -n "$STORAGE_SRC" ] && echo ' e do storage' )" >&2
  read -r answer
  [ "$answer" = "RESTAURAR" ] || die "operação cancelada."
fi

log "== 2/7 Dump de segurança do estado atual =="
if [ "$SAFETY_DUMP" -eq 1 ]; then
  SAFETY_DIR="$BACKUP_DIR/pre-restore"
  install -d -m 700 "$SAFETY_DIR"
  SAFETY="$SAFETY_DIR/major-$(date +%Y%m%d-%H%M%S).dump"
  if compose exec -T postgres sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$SAFETY.tmp"; then
    mv "$SAFETY.tmp" "$SAFETY"
    chmod 600 "$SAFETY"
    log "   estado anterior salvo em $SAFETY"
  else
    rm -f "$SAFETY.tmp"
    log "AVISO: dump de segurança falhou — continuando."
  fi
else
  log "   pulado (--no-safety-dump)."
fi

log "== 3/7 Parando serviços de aplicação (postgres/redis continuam) =="
compose stop api web worker scheduler >/dev/null 2>&1 || true

log "== 4/7 Recriando e restaurando a base =="
compose exec -T postgres pg_restore --list < "$DUMP_FILE" >/dev/null \
  || die "dump inválido (pg_restore --list falhou)."
compose exec -T postgres psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${DB_NAME}' AND pid <> pg_backend_pid();" \
  -c "DROP DATABASE IF EXISTS \"${DB_NAME}\";" \
  -c "CREATE DATABASE \"${DB_NAME}\";" >/dev/null
compose exec -T postgres pg_restore \
  --clean --if-exists --no-owner -U "$DB_USER" -d "$DB_NAME" \
  < "$DUMP_FILE"
reapply_restore_privileges

log "== 5/7 Restaurando storage (se houver no pacote) =="
if [ -n "$STORAGE_SRC" ]; then
  rclone_src_env
  rclone sync "$STORAGE_SRC/" "src:${STORAGE_BUCKET}" --transfers 8 --checkers 16
else
  log "   pacote sem storage-snapshot (backup --db-only) — storage não alterado."
fi

if [ "$NEUTRALIZE" -eq 1 ]; then
  log "== 6/7 Neutralizando PII (sanitize-db.py) =="
  compose --profile migrations run --rm --no-deps -T \
    --entrypoint python migrate - --yes < "$SCRIPT_DIR/sanitize-db.py"
else
  log "== 6/7 Neutralização pulada =="
fi

log "== 7/7 Subindo serviços =="
compose up -d api web worker scheduler >/dev/null 2>&1 || true

log "Restore concluído. Valide login/dados antes de considerar pronto."
