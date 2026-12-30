#!/usr/bin/env bash
# ==============================================================================
# Major — Bootstrap de servidor novo (Ubuntu/Debian)
# ==============================================================================
# Instala Docker, swap, firewall, fail2ban, cria usuário de deploy, clona o repo
# e GERA O .env com senhas alfanuméricas fortes (nunca exibidas no terminal).
#
# Uso:
#   sudo ./infra/scripts/bootstrap-server.sh \
#     --domain major.app \
#     --email admin@major.app \
#     --repo git@github.com:minha-org/major-studio.git
#
# Flags:
#   --domain <dominio>     Domínio base (ex.: major.app)
#   --email <email>        E-mail para Let's Encrypt
#   --repo <url>           URL git do repositório
#   --path <dir>           Diretório de deploy (padrão: /opt/major-studio)
#   --user <nome>          Usuário de deploy (padrão: major)
#   --ssh-port <porta>     Porta SSH (padrão: 22)
#   --ghcr-owner <owner>   Owner das imagens no GHCR (padrão: extraído do repo)
#   --swap-size <size>     Tamanho do swapfile (padrão: 2G)
#   --no-swap              Não criar swapfile
#   --no-clone             Não clonar/atualizar o repositório
#   --no-backup-cron       Não instalar o cron de backup diário
#   -h, --help             Ajuda
#
# Idempotente: pode ser reexecutado sem sobrescrever o .env existente.
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

DOMAIN="${DOMAIN_BASE:-}"
ACME_EMAIL="${ACME_EMAIL:-}"
REPO_URL="${REPO_URL:-}"
DEPLOY_PATH="${DEPLOY_PATH:-/opt/major-studio}"
DEPLOY_USER="${DEPLOY_USER:-major}"
SSH_PORT="${SSH_PORT:-22}"
GHCR_OWNER="${GHCR_OWNER:-}"
SWAP_SIZE="${SWAP_SIZE:-2G}"
ENABLE_SWAP=1
DO_CLONE=1
ENABLE_BACKUP_CRON=1

usage() {
  sed -n '2,32p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
  exit 0
}

while [ $# -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN="${2:-}"; shift 2 ;;
    --email) ACME_EMAIL="${2:-}"; shift 2 ;;
    --repo) REPO_URL="${2:-}"; shift 2 ;;
    --path) DEPLOY_PATH="${2:-}"; shift 2 ;;
    --user) DEPLOY_USER="${2:-}"; shift 2 ;;
    --ssh-port) SSH_PORT="${2:-}"; shift 2 ;;
    --ghcr-owner) GHCR_OWNER="${2:-}"; shift 2 ;;
    --swap-size) SWAP_SIZE="${2:-2G}"; shift 2 ;;
    --no-swap) ENABLE_SWAP=0; shift ;;
    --no-clone) DO_CLONE=0; shift ;;
    --no-backup-cron) ENABLE_BACKUP_CRON=0; shift ;;
    -h|--help) usage ;;
    *) die "argumento desconhecido: $1 (use --help)" ;;
  esac
done

require_root

[ -n "$DOMAIN" ] || die "informe --domain (ex.: major.app)."
[ -n "$ACME_EMAIL" ] || die "informe --email (ex.: admin@major.app)."

# ------------------------------------------------------------------------------
# Detecção de sistema operacional
# ------------------------------------------------------------------------------
# shellcheck disable=SC1091
. /etc/os-release
case " ${ID:-} ${ID_LIKE:-} " in
  *debian*|*ubuntu*) ;;
  *) die "sistema não suportado: ${PRETTY_NAME:-desconhecido}. Use Ubuntu/Debian." ;;
esac

# ------------------------------------------------------------------------------
# Pacotes básicos
# ------------------------------------------------------------------------------
log "Instalando pacotes básicos..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y --no-install-recommends \
  adduser ca-certificates curl gnupg git openssl python3 sudo ufw fail2ban unattended-upgrades \
  rclone bzip2

# ------------------------------------------------------------------------------
# Swap e Tuning de Kernel (evita OOM em VPS e otimiza Redis/PostgreSQL)
# ------------------------------------------------------------------------------
if [ "$ENABLE_SWAP" -eq 1 ]; then
  if [ "$(swapon --show | wc -l)" -eq 0 ] && [ ! -f /swapfile ]; then
    log "Criando /swapfile de $SWAP_SIZE..."
    if command -v fallocate >/dev/null 2>&1; then
      fallocate -l "$SWAP_SIZE" /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
    else
      dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
    fi
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    if ! grep -q '^/swapfile ' /etc/fstab; then
      printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
    fi
  fi
fi

cat > /etc/sysctl.d/99-major.conf <<'EOF'
vm.swappiness=10
vm.overcommit_memory=1
EOF
sysctl --system >/dev/null 2>&1 || true

# ------------------------------------------------------------------------------
# Usuário de deploy
# ------------------------------------------------------------------------------
if ! id -u "$DEPLOY_USER" >/dev/null 2>&1; then
  log "Criando usuário de deploy: $DEPLOY_USER"
  adduser --disabled-password --gecos "" "$DEPLOY_USER"
fi

# Reaproveita a chave SSH já autorizada para o root (conteúdo não é exibido)
if [ -s /root/.ssh/authorized_keys ] && [ ! -s "/home/$DEPLOY_USER/.ssh/authorized_keys" ]; then
  install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh"
  install -m 600 -o "$DEPLOY_USER" -g "$DEPLOY_USER" \
    /root/.ssh/authorized_keys "/home/$DEPLOY_USER/.ssh/authorized_keys"
  log "Chave SSH autorizada replicada para $DEPLOY_USER (conteúdo preservado)."
fi

# ------------------------------------------------------------------------------
# Docker (repositório oficial)
# ------------------------------------------------------------------------------
if ! command -v docker >/dev/null 2>&1; then
  log "Instalando Docker Engine..."
  install -m 0755 -d /etc/apt/keyrings
  docker_key_tmp="$(mktemp)"
  curl -fsSL --retry 3 "https://download.docker.com/linux/${ID}/gpg" -o "$docker_key_tmp"
  expected_fpr="9DC858229FC7DD38854AE2D88D81803C0EBFCD88"
  actual_fpr="$(gpg --show-keys --with-colons "$docker_key_tmp" 2>/dev/null \
    | awk -F: '$1 == "fpr" { print toupper($10); exit }')"
  if [ "$actual_fpr" != "$expected_fpr" ]; then
    rm -f "$docker_key_tmp"
    die "fingerprint da chave apt do Docker divergente (esperado $expected_fpr, obtido ${actual_fpr:-vazio})."
  fi
  install -m 0644 "$docker_key_tmp" /etc/apt/keyrings/docker.asc
  rm -f "$docker_key_tmp"
  printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/%s %s stable\n' \
    "$(dpkg --print-architecture)" "$ID" "${VERSION_CODENAME}" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y --no-install-recommends \
    docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

systemctl enable --now docker
usermod -aG docker "$DEPLOY_USER"

# ------------------------------------------------------------------------------
# restic (release oficial — o pacote do apt costuma ser antigo demais)
# ------------------------------------------------------------------------------
RESTIC_VERSION="${RESTIC_VERSION:-0.17.3}"
# SHA-256 oficiais do release restic 0.17.3 (SHA256SUMS). Para outra versão,
# defina RESTIC_SHA256_AMD64/RESTIC_SHA256_ARM64; mismatch aborta o bootstrap.
RESTIC_SHA256_AMD64="${RESTIC_SHA256_AMD64:-5097faeda6aa13167aae6e36efdba636637f8741fed89bbf015678334632d4d3}"
RESTIC_SHA256_ARM64="${RESTIC_SHA256_ARM64:-db27b803534d301cef30577468cf61cb2e242165b8cd6d8cd6efd7001be2e557}"
if ! command -v restic >/dev/null 2>&1; then
  log "Instalando restic $RESTIC_VERSION (release oficial, SHA-256 verificado)..."
  arch="$(dpkg --print-architecture)"
  case "$arch" in
    amd64) restic_arch="amd64"; expected_sha="$RESTIC_SHA256_AMD64" ;;
    arm64) restic_arch="arm64"; expected_sha="$RESTIC_SHA256_ARM64" ;;
    *) die "arquitetura $arch não suportada para instalação do restic." ;;
  esac
  [ -n "$expected_sha" ] || die "SHA-256 do restic não definido para $arch."
  tmp_dir="$(mktemp -d)"
  cleanup_restic_tmp() { rm -rf "$tmp_dir"; }
  trap cleanup_restic_tmp EXIT HUP INT TERM
  curl -fsSL --retry 3 \
    "https://github.com/restic/restic/releases/download/v${RESTIC_VERSION}/restic_${RESTIC_VERSION}_linux_${restic_arch}.bz2" \
    -o "$tmp_dir/restic.bz2"
  printf '%s  %s\n' "$expected_sha" "$tmp_dir/restic.bz2" | sha256sum -c -
  bzip2 -d -f "$tmp_dir/restic.bz2"
  install -m 0755 "$tmp_dir/restic" /usr/local/bin/restic
  rm -rf "$tmp_dir"
  trap - EXIT HUP INT TERM
fi

# ------------------------------------------------------------------------------
# Firewall (apenas SSH, HTTP e HTTPS)
# ------------------------------------------------------------------------------
log "Configurando UFW (SSH $SSH_PORT, 80 e 443)..."
ufw default deny incoming
ufw default allow outgoing
ufw allow "${SSH_PORT}/tcp" comment 'SSH'
ufw allow 80/tcp comment 'HTTP'
ufw allow 443/tcp comment 'HTTPS'
ufw --force enable

# Oracle Cloud (Always Free/OCI) Ubuntu images trazem regras iptables
# persistentes que podem bloquear 80/443 mesmo com UFW habilitado.
# Detecta OCI e adiciona regras explícitas no topo do INPUT, persistindo.
if cat /sys/class/dmi/id/chassis_asset_tag /sys/class/dmi/id/sys_vendor \
    /sys/class/dmi/id/product_name 2>/dev/null | grep -qiE 'oracle|oci'; then
  log "Oracle Cloud detectado: adicionando regras iptables para 80/443..."
  if command -v iptables >/dev/null 2>&1; then
    for port in 80 443; do
      iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null \
        || iptables -I INPUT 1 -p tcp --dport "$port" -m state --state NEW -j ACCEPT
    done
  fi
  if command -v netfilter-persistent >/dev/null 2>&1; then
    netfilter-persistent save >/dev/null 2>&1 || true
  elif [ -d /etc/iptables ] && command -v iptables-save >/dev/null 2>&1; then
    iptables-save > /etc/iptables/rules.v4
  fi
  log "AVISO Oracle: libere também TCP 22, 80 e 443 no Security List/NSG da VCN (Ingress)."
fi

# ------------------------------------------------------------------------------
# fail2ban e atualizações de segurança automáticas
# ------------------------------------------------------------------------------
systemctl enable --now fail2ban
systemctl enable --now unattended-upgrades

# ------------------------------------------------------------------------------
# Repositório
# ------------------------------------------------------------------------------
install -d -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$DEPLOY_PATH"

if [ "$DO_CLONE" -eq 1 ]; then
  if [ -d "$DEPLOY_PATH/.git" ]; then
    log "Atualizando repositório existente..."
    sudo -u "$DEPLOY_USER" git -C "$DEPLOY_PATH" pull --ff-only || \
      log "AVISO: git pull falhou; mantendo a versão local."
  elif [ -z "$REPO_URL" ]; then
    log "AVISO: --repo não informado; pulando clone."
  elif [ -z "$(ls -A "$DEPLOY_PATH" 2>/dev/null || true)" ]; then
    log "Clonando repositório..."
    sudo -u "$DEPLOY_USER" git clone "$REPO_URL" "$DEPLOY_PATH"
  else
    die "$DEPLOY_PATH existe e não é um repositório git vazio."
  fi
fi

chown -R "$DEPLOY_USER:$DEPLOY_USER" "$DEPLOY_PATH"

# ------------------------------------------------------------------------------
# Geração de segredos (alfanuméricos fortes)
# ------------------------------------------------------------------------------
# Gera N caracteres [A-Za-z0-9] usando CSPRNG do sistema.
gen_alnum() {
  local length="${1:-48}" value=""
  while [ "${#value}" -lt "$length" ]; do
    value+="$(openssl rand -base64 96 | LC_ALL=C tr -dc 'A-Za-z0-9')"
  done
  printf '%s' "${value:0:length}"
}

if [ -n "$GHCR_OWNER" ]; then
  GHCR_OWNER="${GHCR_OWNER,,}"
elif [ -n "$REPO_URL" ]; then
  _tmp="${REPO_URL%.git}"
  _tmp="${_tmp%/*}"
  GHCR_OWNER="${_tmp##*[:/]}"
  GHCR_OWNER="${GHCR_OWNER,,}"
else
  GHCR_OWNER="change-me"
fi

ENV_PATH="$DEPLOY_PATH/.env"

if [ -f "$ENV_PATH" ]; then
  log "AVISO: $ENV_PATH já existe — mantido sem alterações (nenhum segredo foi regenerado)."
else
  log "Gerando $ENV_PATH com senhas alfanuméricas fortes..."
  PG_PASS="$(gen_alnum 48)"
  PG_APP_PASS="$(gen_alnum 48)"
  REDIS_PASS="$(gen_alnum 48)"
  JWT_SECRET="$(gen_alnum 64)"
  APP_SECRET="$(gen_alnum 64)"
  ENC_KEY="$(gen_alnum 64)"
  WEBHOOK_SECRET="$(gen_alnum 48)"
  VERIFY_TOKEN="$(gen_alnum 32)"
  INTERNAL_TOKEN="$(gen_alnum 48)"
  STEP_UP_SECRET="$(gen_alnum 64)"
  STORAGE_KEY="major_storage"
  STORAGE_SECRET="$(gen_alnum 48)"
  PG_USER="major"
  PG_APP_USER="major_app"
  PG_SYSTEM_USER="major_system"
  PG_DB="major"

  umask 077
  ENV_TMP="$(mktemp)"
  cat > "$ENV_TMP" <<EOF
# Gerado automaticamente por bootstrap-server.sh — NUNCA comitar.
# Senhas alfanuméricas geradas com CSPRNG (openssl).

DOMAIN_BASE=$DOMAIN
ACME_EMAIL=$ACME_EMAIL
CF_DNS_API_TOKEN=

API_IMAGE=ghcr.io/$GHCR_OWNER/major-api
WEB_IMAGE=ghcr.io/$GHCR_OWNER/major-web
# OBRIGATÓRIO: defina a tag imutável da release (ex.: v1.2.3 ou sha-<commit>).
# IMAGE_TAG=latest é proibido em produção.
IMAGE_TAG=

POSTGRES_DB=$PG_DB
POSTGRES_USER=$PG_USER
POSTGRES_PASSWORD=$PG_PASS
POSTGRES_APP_USER=$PG_APP_USER
POSTGRES_APP_PASSWORD=$PG_APP_PASS
# Role NOLOGIN + BYPASSRLS, sem senha/login: dona das funções SECURITY DEFINER
# (migration 0057) usadas pelo console master/workers.
POSTGRES_SYSTEM_USER=$PG_SYSTEM_USER
# Conexão runtime única (API/worker/scheduler): usa role major_app (NOSUPERUSER + NOBYPASSRLS)
DATABASE_URL=postgresql+asyncpg://$PG_APP_USER:$PG_APP_PASS@postgres:5432/$PG_DB
# Conexão de migrations (Alembic DDL): usa owner major — NUNCA exposta ao runtime
MIGRATION_DATABASE_URL=postgresql+asyncpg://$PG_USER:$PG_PASS@postgres:5432/$PG_DB

REDIS_PASSWORD=$REDIS_PASS
REDIS_URL=redis://:$REDIS_PASS@redis:6379/0

APP_NAME=Major Studio
APP_ENV=production
APP_DEBUG=false
LOG_LEVEL=INFO
TZ=UTC
DEFAULT_TENANT_TIMEZONE=America/Sao_Paulo
APP_SECRET_KEY=$APP_SECRET
ENCRYPTION_KEY=$ENC_KEY
JWT_SECRET_KEY=$JWT_SECRET
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=15
JWT_REFRESH_TOKEN_EXPIRE_DAYS=7
# Token interno dos endpoints internos (X-Internal-Token) — gerado automaticamente.
INTERNAL_API_TOKEN=$INTERNAL_TOKEN
# Cadastro público fechado em produção por padrão. Para criar uma clínica
# controladamente use header X-Internal-Token=$INTERNAL_TOKEN em POST /api/v1/tenants
# ou altere temporariamente para true.
PUBLIC_SIGNUP_ENABLED=false
# Console master /sistema: vazio por padrão (rota responde 503).
# Preencha manualmente se quiser habilitar; o bootstrap não gera essa senha.
SYSTEM_ADMIN_PASSWORD=
# Segredo HMAC do step-up token do console master /sistema (obrigatório).
# Gere o token no servidor para a ação/tenant:
#   sudo -u major ./infra/scripts/system-step-up.sh <action> <tenant_uuid> [ttl_seconds]
# Copie o token e cole no painel /sistema (expira em 60s por padrão, uso único).
SYSTEM_STEP_UP_SECRET=$STEP_UP_SECRET

# WhatsApp Embedded Signup / Tech Provider (Meta).
# Preencha APP_ID/APP_SECRET/CONFIG_ID após criar o app na Meta.
# WHATSAPP_TEST_NUMBER_ENABLED não é habilitado em produção.
WHATSAPP_ENABLED=true
WHATSAPP_PROVIDER=meta
WHATSAPP_GRAPH_VERSION=v27.0
WHATSAPP_APP_ID=
WHATSAPP_APP_SECRET=
WHATSAPP_CONFIG_ID=
WHATSAPP_VERIFY_TOKEN=$VERIFY_TOKEN

# Chaves de IA são configuradas por tenant na UI; não são geradas pelo bootstrap.
AI_PROVIDER=openai
AI_MODEL=gpt-4o-mini
AI_API_KEY=
WHISPER_PROVIDER=groq
WHISPER_API_KEY=

# OBRIGATÓRIO: defina o provedor real de pagamentos. `mock` é proibido em produção.
PAYMENT_PROVIDER=
PAYMENT_API_KEY=
PAYMENT_WEBHOOK_SECRET=$WEBHOOK_SECRET

# Storage privado self-contained (SeaweedFS interno; bucket criado no startup).
STORAGE_PROVIDER=s3
STORAGE_BUCKET=major-private
STORAGE_REGION=us-east-1
STORAGE_ENDPOINT=http://seaweedfs:8333
# Opcional: endpoint do backup no host (vazio = rewrite seaweedfs -> 127.0.0.1).
STORAGE_BACKUP_ENDPOINT=
# Opcional para S3 externo: endpoint público das URLs pré-assinadas.
# Vazio no compose self-hosted = https://storage.$DOMAIN.
STORAGE_PUBLIC_ENDPOINT=
STORAGE_ACCESS_KEY_ID=$STORAGE_KEY
STORAGE_SECRET_ACCESS_KEY=$STORAGE_SECRET
STORAGE_PRESIGNED_URL_TTL_SECONDS=60

EMAIL_PROVIDER=smtp
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
EMAIL_FROM=noreply@$DOMAIN
SENTRY_DSN=
BACKUP_WEBHOOK_ALERT_URL=
BACKUP_HEALTHCHECK_URL=
EOF

  install -m 600 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$ENV_TMP" "$ENV_PATH"
  rm -f "$ENV_TMP"
  unset PG_PASS PG_APP_PASS REDIS_PASS JWT_SECRET APP_SECRET ENC_KEY WEBHOOK_SECRET VERIFY_TOKEN INTERNAL_TOKEN STEP_UP_SECRET STORAGE_KEY STORAGE_SECRET
  log "Segredos gravados em $ENV_PATH (chmod 600). Valores não exibidos."
fi

# ------------------------------------------------------------------------------
# Credenciais do backup offsite (restic) — template, preencher à mão
# ------------------------------------------------------------------------------
RESTIC_ENV="/root/.restic-env"
if [ ! -f "$RESTIC_ENV" ]; then
  log "Preparando $RESTIC_ENV (template — preencha antes do 1º backup)."
  install -m 600 "$DEPLOY_PATH/infra/scripts/restic-env.example" "$RESTIC_ENV"
fi

# ------------------------------------------------------------------------------
# Backup diário (cron)
# ------------------------------------------------------------------------------
if [ "$ENABLE_BACKUP_CRON" -eq 1 ]; then
  log "Instalando cron diário de backup (03:15) e teste mensal de restore..."
  cat > /etc/cron.d/major-backup <<EOF
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
15 3 * * * root cd $DEPLOY_PATH && ./infra/scripts/backup.sh >> /var/log/major-backup.log 2>&1
5 4 1-7 * * root [ "\$(date +\%u)" = "7" ] && cd $DEPLOY_PATH && ./infra/scripts/test-restore.sh >> /var/log/major-test-restore.log 2>&1
EOF
  chmod 644 /etc/cron.d/major-backup
fi

# ------------------------------------------------------------------------------
# Resumo (sem segredos)
# ------------------------------------------------------------------------------
cat <<EOF

============================================================
 Bootstrap concluído
============================================================
 Domínio:        $DOMAIN
 Deploy path:    $DEPLOY_PATH
 Usuário:        $DEPLOY_USER
 Imagens GHCR:   ghcr.io/$GHCR_OWNER/major-{api,web}
 Env:            $ENV_PATH (chmod 600)

 Próximos passos:
 1. DNS (registros A para o IP deste servidor):
      $DOMAIN
      api.$DOMAIN
      app.$DOMAIN
      storage.$DOMAIN  (obrigatório p/ anexos no celular e no web)
      *.$DOMAIN   (opcional: subdomínio por clínica)

 2. Revise $ENV_PATH e preencha integrações manuais:
      IMAGE_TAG (OBRIGATÓRIO: tag imutável da release, ex.: v1.2.3 ou sha-<commit>; nunca latest)
      PAYMENT_PROVIDER (OBRIGATÓRIO: provedor real; mock é proibido em produção)
      SMTP_HOST/SMTP_USER/SMTP_PASSWORD (EMAIL_PROVIDER=smtp já ativo)
      WHATSAPP_APP_ID/WHATSAPP_APP_SECRET/WHATSAPP_CONFIG_ID
      SYSTEM_ADMIN_PASSWORD (opcional; necessário p/ console master /sistema)
      STORAGE_* aponta para o SeaweedFS interno (bucket major-private criado no startup)

     Console master /sistema (step-up):
      O bootstrap já gerou SYSTEM_STEP_UP_SECRET no .env (chmod 600; nunca
      logue nem comite). Para cada mutação sensível, gere um token curto
      (padrão 60s, uso único) vinculado à ação e ao tenant e cole no painel
      /sistema:
        sudo -u $DEPLOY_USER $DEPLOY_PATH/infra/scripts/system-step-up.sh <action> <tenant_uuid> [ttl_seconds]
      Ações: tenant.profile, tenant.billing, tenant.payment, tenant.block,
      tenant.unblock, tenant.cancel, tenant.reactivate.
      Em ambientes existentes sem SYSTEM_STEP_UP_SECRET, adicione a variável
      com 64 chars alfanuméricos fortes ao .env e recrie a API; aplique a
      migration 0057 pelo serviço one-off `migrate` (funções SECURITY DEFINER
      com owner major_system NOLOGIN/BYPASSRLS).

 3. GHCR (se os pacotes forem privados):
      crie um PAT com read:packages e salve em $DEPLOY_PATH/.ghcr-token
      chmod 600 $DEPLOY_PATH/.ghcr-token

 4. GitHub > Settings > Secrets and variables > Actions (ambiente develop):
      DEV_DEPLOY_HOST, DEV_DEPLOY_USER, DEV_DEPLOY_SSH_KEY,
      DEV_DEPLOY_PORT (opcional), DEV_DEPLOY_PATH (opcional),
      DEV_DEPLOY_KNOWN_HOSTS (recomendado)

 5. Primeiro deploy:
      sudo -u $DEPLOY_USER bash $DEPLOY_PATH/infra/scripts/deploy.sh

 6. Backup offsite (restic):
      preencha /root/.restic-env e rode: restic init
      depois valide: sudo -i $DEPLOY_PATH/infra/scripts/backup.sh
      e teste o restore: sudo -i $DEPLOY_PATH/infra/scripts/test-restore.sh
      Guarde RESTIC_PASSWORD/credenciais do bucket FORA do servidor (cofre/senhas).

 7. Oracle Cloud Always Free:
      libere TCP 22/80/443 no Security List/NSG da VCN e use IP público reservado;
      veja docs/plan/oracle-always-free.md e docs/plan/migracao-servidor.md.

 Observação: o usuário $DEPLOY_USER precisa reconectar para usar o Docker
 sem sudo (grupo docker).
============================================================
EOF
