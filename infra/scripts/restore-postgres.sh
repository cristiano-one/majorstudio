#!/usr/bin/env bash
# ==============================================================================
# Major — Restore do PostgreSQL
# ==============================================================================
# ATENÇÃO: sobrescreve os dados atuais do banco.
#
# Uso:
#   ./infra/scripts/restore-postgres.sh backups/postgres/major-20260101-031500.dump
#   ./infra/scripts/restore-postgres.sh <arquivo> --yes
#   ./infra/scripts/restore-postgres.sh <arquivo> --yes --sha256=<hex>
#
# Exige checksum SHA-256 (sidecar <arquivo>.sha256, MANIFEST.txt ou --sha256).
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

require_env_file
cd "$MAJOR_ROOT"

dump_file=""
dump_sha256=""
assume_yes=0

for a in "$@"; do
  case "$a" in
    --yes|-y) assume_yes=1 ;;
    --sha256=*) dump_sha256="${a#*=}" ;;
    -*) die "opção desconhecida: $a (use --yes ou --sha256=<hex>)" ;;
    *) dump_file="$a" ;;
  esac
done

[ -n "$dump_file" ] || die "informe o arquivo de dump."
[ -f "$dump_file" ] || die "arquivo não encontrado: $dump_file"
umask 077

log "Verificando integridade do dump (SHA-256)..."
verify_dump_checksum "$dump_file" "$dump_sha256"

if [ "$assume_yes" -ne 1 ]; then
  printf 'Isso substituirá TODOS os dados do banco. Digite "RESTAURAR" para continuar: ' >&2
  read -r answer
  [ "$answer" = "RESTAURAR" ] || die "operação cancelada."
fi

log "Validando dump..."
compose exec -T postgres pg_restore --list < "$dump_file" >/dev/null \
  || die "dump inválido."

log "Restaurando $dump_file ..."
compose exec -T postgres sh -c \
  'exec pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < "$dump_file"
reapply_restore_privileges

log "Restore concluído. Recomenda-se rodar as migrations (alembic upgrade head)."
