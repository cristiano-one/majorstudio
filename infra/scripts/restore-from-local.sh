#!/usr/bin/env bash
# ==============================================================================
# Major — Envia um pacote .tar (backup-to-local.sh) e restaura no nó de destino
# ==============================================================================
# Executar no seu computador, NÃO no servidor. Envia o pacote por rsync e
# dispara o restore-package.sh no nó. O caminho inverso do backup-to-local.sh:
#
#   backup-to-local.sh    prod-1                       # baixa
#   restore-from-local.sh homolog --neutralize         # devolve anonimizado
#
# Uso: restore-from-local.sh <host-ssh> [arquivo.tar] [opções]
#   host-ssh     destino: alias do ~/.ssh/config ou usuario@ip
#   arquivo.tar  pacote a enviar (default: o major-*.tar mais recente de --dir)
#
# Opções:
#   --dir=CAMINHO      onde procurar os backups locais (default: $MAJOR_BACKUPS_DIR)
#   --remote-base=P    caminho do repo no nó (default: /opt/major-studio)
#   --keep-remote      não apaga o .tar do staging do nó ao final
#
# Repassadas ao restore-package.sh no nó (ver a documentação dele):
#   --yes  --neutralize  --no-safety-dump
#
# O download/upload usa rsync --partial --inplace: uma queda no meio retoma de
# onde parou. Não comprime a transferência (o .tar já contém dump e objetos
# comprimidos).
# ==============================================================================

set -euo pipefail
umask 077

BACKUPS_ROOT="${MAJOR_BACKUPS_DIR:-$HOME/Backups/major}"
REMOTE_BASE="/opt/major-studio"
SEARCH_DIR=""
LOCAL_FILE=""
LOCAL_SHA_INPUT=""
KEEP_REMOTE=0
REMOTE_OPTS=()
ARGS=()

for a in "$@"; do
  case "$a" in
    --dir=*)         SEARCH_DIR="${a#*=}" ;;
    --remote-base=*) REMOTE_BASE="${a#*=}" ;;
    --sha256=*)      LOCAL_SHA_INPUT="${a#*=}" ;;
    --keep-remote)   KEEP_REMOTE=1 ;;
    --yes|-y|--neutralize|--no-safety-dump)
                     REMOTE_OPTS+=("$a") ;;
    -*) echo "ERRO: opção desconhecida '$a'" >&2; exit 1 ;;
    *)  ARGS+=("$a") ;;
  esac
done

if [[ ${#ARGS[@]} -lt 1 || ${#ARGS[@]} -gt 2 ]]; then
  grep '^# ' "$0" | head -26
  exit 1
fi
SSH_HOST="${ARGS[0]}"
LOCAL_FILE="${ARGS[1]:-}"

for bin in ssh rsync; do
  command -v "$bin" >/dev/null || { echo "ERRO: '$bin' não encontrado no PATH local" >&2; exit 1; }
done
human() { numfmt --to=iec --suffix=B "$1" 2>/dev/null || echo "$1 bytes"; }

if [[ -z "$LOCAL_FILE" ]]; then
  [[ -n "$SEARCH_DIR" ]] || SEARCH_DIR="$BACKUPS_ROOT"
  [[ -d "$SEARCH_DIR" ]] || {
    echo "ERRO: diretório de backups '$SEARCH_DIR' não existe." >&2
    echo "      Informe o arquivo direto, use --dir=CAMINHO ou exporte MAJOR_BACKUPS_DIR." >&2
    exit 1
  }
  LOCAL_FILE="$(find "$SEARCH_DIR" -maxdepth 1 -type f -name 'major-*.tar' -printf '%T@\t%p\n' \
    | sort -rn | head -n1 | cut -d$'\t' -f2-)"
  [[ -n "$LOCAL_FILE" ]] || { echo "ERRO: nenhum major-*.tar encontrado em $SEARCH_DIR" >&2; exit 1; }
  echo "Selecionado o mais recente de $SEARCH_DIR:"
fi

[[ -f "$LOCAL_FILE" ]] || { echo "ERRO: arquivo '$LOCAL_FILE' não encontrado" >&2; exit 1; }
[[ -s "$LOCAL_FILE" ]] || { echo "ERRO: arquivo '$LOCAL_FILE' está vazio" >&2; exit 1; }
LOCAL_FILE=$(readlink -f "$LOCAL_FILE")
FILE_SIZE=$(stat -c %s "$LOCAL_FILE")

# Exige checksum SHA-256 confiável (--sha256=... ou <arquivo>.sha256 gerado
# pelo backup-to-local/backup-package) antes de enviar/restaurar o pacote.
if [[ -z "$LOCAL_SHA_INPUT" ]]; then
  if [[ -f "$LOCAL_FILE.sha256" && ! -L "$LOCAL_FILE.sha256" ]]; then
    read -r LOCAL_SHA_INPUT _ < "$LOCAL_FILE.sha256" || true
  else
    echo "ERRO: checksum SHA-256 obrigatório: informe --sha256=<hex> ou forneça $LOCAL_FILE.sha256" >&2
    exit 1
  fi
fi
LOCAL_SHA_INPUT="$(printf '%s' "$LOCAL_SHA_INPUT" | tr '[:upper:]' '[:lower:]')"
[[ "$LOCAL_SHA_INPUT" =~ ^[0-9a-f]{64}$ ]] || {
  echo "ERRO: checksum SHA-256 inválido (esperado 64 hex)." >&2
  exit 1
}
ACTUAL_SHA="$(sha256sum "$LOCAL_FILE" | cut -d' ' -f1)"
[[ "$ACTUAL_SHA" == "$LOCAL_SHA_INPUT" ]] || {
  echo "ERRO: SHA-256 de '$LOCAL_FILE' diverge (esperado=$LOCAL_SHA_INPUT, obtido=$ACTUAL_SHA)." >&2
  exit 1
}

# Fail-closed: pacote com storage-snapshot não pode ser restaurado com
# --neutralize (o storage não é sanitizado).
if [[ " ${REMOTE_OPTS[*]} " == *" --neutralize "* ]]; then
  if tar -tf "$LOCAL_FILE" 2>/dev/null | grep -qE '(^|/)storage-snapshot(/|$)'; then
    echo "ERRO: pacote contém storage-snapshot; --neutralize exige pacote --db-only." >&2
    exit 1
  fi
fi

# Magic bytes do tar (ustar) — descobrir um arquivo errado antes de subir GB.
MAGIC=$(LC_ALL=C head -c 265 "$LOCAL_FILE" | LC_ALL=C tr -d '[:cntrl:]')
[[ "$MAGIC" == *ustar* ]] || {
  echo "ERRO: '$LOCAL_FILE' não parece um .tar (esperado pacote do backup-package.sh)." >&2
  exit 1
}

echo "  arquivo: $LOCAL_FILE ($(human "$FILE_SIZE"))"
echo "  destino: $SSH_HOST"
echo

REMOTE_SCRIPT="$REMOTE_BASE/infra/scripts/restore-package.sh"
REMOTE_DIR=".major-restore"

echo "== 1/4 Verificando o nó"
PREFLIGHT=$(ssh -n "$SSH_HOST" "
    test -x '$REMOTE_SCRIPT' && echo SCRIPT_OK || echo SCRIPT_MISSING
    echo \"\$HOME\"
    df -B1 --output=avail \"\$HOME\" | tail -1
    df -B1 --output=avail /var/lib | tail -1
")
mapfile -t PF <<< "$PREFLIGHT"
if [[ "${PF[0]}" != "SCRIPT_OK" ]]; then
  echo "ERRO: $REMOTE_SCRIPT não existe ou não é executável em $SSH_HOST." >&2
  echo "      Atualize o repo no nó (git pull em $REMOTE_BASE) e garanta o chmod +x." >&2
  exit 1
fi
REMOTE_HOME="${PF[1]}"
AVAIL_HOME="${PF[2]}"
AVAIL_VAR="${PF[3]}"
if (( AVAIL_HOME < FILE_SIZE )); then
  echo "ERRO: sem espaço no HOME do nó para o staging: $(human "$AVAIL_HOME") livre, arquivo de $(human "$FILE_SIZE")." >&2
  exit 1
fi
if (( AVAIL_VAR < FILE_SIZE * 3 )); then
  echo "AVISO: /var/lib no nó tem $(human "$AVAIL_VAR") livres; a restauração costuma"
  echo "       precisar de ~3x o arquivo ($(human $((FILE_SIZE * 3)))) durante a extração."
fi
echo "   ok — staging em ~/$REMOTE_DIR"

REMOTE_FILE="$REMOTE_DIR/$(basename "$LOCAL_FILE")"
ssh -n "$SSH_HOST" "umask 077 && mkdir -p '$REMOTE_DIR' && chmod 700 '$REMOTE_DIR'"

cleanup_remote() {
  (( KEEP_REMOTE )) && { echo "Staging mantido em $SSH_HOST:~/$REMOTE_FILE (modo 600, diretório 700; --keep-remote)."; return 0; }
  ssh -n "$SSH_HOST" "rm -rf '$REMOTE_DIR'" 2>/dev/null || \
    echo "AVISO: não consegui limpar $SSH_HOST:~/$REMOTE_DIR — remova à mão." >&2
}
trap cleanup_remote EXIT

echo "== 2/4 Enviando o pacote ($(human "$FILE_SIZE"))"
rsync --partial --inplace --chmod=F600 --progress --human-readable \
  "$LOCAL_FILE" "$SSH_HOST:$REMOTE_FILE"

echo
echo "== 3/4 Restaurando no nó"
# -t: o restore-package.sh pede confirmação interativa ("RESTAURAR") sem --yes.
REMOTE_CMD=$(printf '%q ' "$REMOTE_SCRIPT" "$REMOTE_HOME/$REMOTE_FILE" \
  "--sha256=$LOCAL_SHA_INPUT" "${REMOTE_OPTS[@]}")
ssh -t "$SSH_HOST" "$REMOTE_CMD"

echo
echo "== 4/4 Limpando o staging do nó"
# (a limpeza acontece no trap EXIT acima)
