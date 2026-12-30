#!/usr/bin/env bash
# ==============================================================================
# Major Studio — Gera token step-up de uso único para o console master
# ==============================================================================
# Uso:
#   ./infra/scripts/system-step-up.sh <action> <tenant_uuid> [ttl_seconds]
#
# Ações permitidas:
#   tenant.profile    tenant.billing    tenant.payment
#   tenant.block      tenant.unblock    tenant.cancel
#   tenant.reactivate
#
# Exemplo:
#   ./infra/scripts/system-step-up.sh tenant.block \
#     11111111-1111-1111-1111-111111111111 60
#
# O token é impresso SOMENTE no stdout; o segredo (SYSTEM_STEP_UP_SECRET) é
# lido do arquivo de ambiente e nunca é impresso/argumentado. Cada token vale
# para uma única requisição (TTL padrão 60s, máximo 300s).
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

usage() {
  cat <<'EOF'
Uso:
  ./infra/scripts/system-step-up.sh <action> <tenant_uuid> [ttl_seconds]

Ações permitidas:
  tenant.profile
  tenant.billing
  tenant.payment
  tenant.block
  tenant.unblock
  tenant.cancel
  tenant.reactivate

Argumentos:
  action       Ação sensível do console master (lista acima)
  tenant_uuid  UUID do tenant alvo
  ttl_seconds  Validade em segundos (padrão 60, mínimo 1, máximo 300)

Exemplo:
  ./infra/scripts/system-step-up.sh tenant.block \
    11111111-1111-1111-1111-111111111111 60

O token gerado deve ser enviado no header X-System-Step-Up-Token e é de uso
único (consumido no servidor). O segredo é lido de SYSTEM_STEP_UP_SECRET no
arquivo de ambiente (MAJOR_ENV_FILE).
EOF
}

ACTION=""
TENANT_ID=""
TTL_RAW="60"
POSITIONAL=0

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --)
      shift
      break
      ;;
    -*)
      die "flag desconhecida: $1 (use --help)"
      ;;
    *)
      POSITIONAL=$((POSITIONAL + 1))
      case "$POSITIONAL" in
        1) ACTION="$1" ;;
        2) TENANT_ID="$1" ;;
        3) TTL_RAW="$1" ;;
        *) die "argumentos extras não permitidos (use --help)" ;;
      esac
      shift
      ;;
  esac
done

while [ $# -gt 0 ]; do
  POSITIONAL=$((POSITIONAL + 1))
  case "$POSITIONAL" in
    1) ACTION="$1" ;;
    2) TENANT_ID="$1" ;;
    3) TTL_RAW="$1" ;;
    *) die "argumentos extras não permitidos (use --help)" ;;
  esac
  shift
done

[ "$POSITIONAL" -ge 2 ] || die "informe <action> e <tenant_uuid> (use --help)."

case "$ACTION" in
  tenant.profile|tenant.billing|tenant.payment|tenant.block|tenant.unblock|tenant.cancel|tenant.reactivate)
    ;;
  *)
    die "action inválida (use --help para ver as ações permitidas)."
    ;;
esac

if ! [[ "$TENANT_ID" =~ ^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$ ]]; then
  die "tenant_uuid inválido (informe um UUID)."
fi

if ! [[ "$TTL_RAW" =~ ^[0-9]{1,3}$ ]]; then
  die "ttl_seconds deve ser um inteiro entre 1 e 300."
fi
TTL_NUM=$((10#$TTL_RAW))
if [ "$TTL_NUM" -lt 1 ] || [ "$TTL_NUM" -gt 300 ]; then
  die "ttl_seconds deve estar entre 1 e 300."
fi

require_env_file

if ! command -v python3 >/dev/null 2>&1; then
  die "python3 (>= 3.10) é necessário para gerar o token step-up."
fi
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
  die "python3 >= 3.10 é necessário para gerar o token step-up."
fi

SECRET="$(env_get SYSTEM_STEP_UP_SECRET)"
if [ -z "$SECRET" ] || [ "${#SECRET}" -lt 32 ]; then
  die "SYSTEM_STEP_UP_SECRET ausente ou curto demais no arquivo de ambiente."
fi
SECRET_UPPER="${SECRET^^}"
case "$SECRET_UPPER" in
  *CHANGE_ME*|*CHANGEME*|*CHANGE-ME*)
    die "SYSTEM_STEP_UP_SECRET inseguro no arquivo de ambiente."
    ;;
esac

STEP_UP_TOKEN=""
if ! STEP_UP_TOKEN="$(
  SYSTEM_STEP_UP_SECRET="$SECRET" \
  PYTHONPATH="$MAJOR_ROOT/services/api${PYTHONPATH:+:$PYTHONPATH}" \
  PYTHONDONTWRITEBYTECODE=1 \
  python3 - "$ACTION" "$TENANT_ID" "$TTL_NUM" <<'PY'
import os
import sys

from app.core.system_step_up import create_step_up_token

try:
    token = create_step_up_token(
        secret=os.environ.get("SYSTEM_STEP_UP_SECRET", ""),
        action=sys.argv[1],
        tenant_id=sys.argv[2],
        ttl_seconds=int(sys.argv[3]),
    )
except Exception:
    sys.stderr.write("Falha ao gerar token de step-up.\n")
    raise SystemExit(1) from None
sys.stdout.write(token)
PY
)"; then
  die "falha ao gerar token de step-up."
fi

[ -n "$STEP_UP_TOKEN" ] || die "falha ao gerar token de step-up."
printf '%s\n' "$STEP_UP_TOKEN"
