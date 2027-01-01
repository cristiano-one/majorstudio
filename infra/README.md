# 🚀 Infraestrutura e Deploy — Major Studio

Runbook de instalação, deploy e operação dos ambientes.

> **Nunca** comite `.env`, `.ghcr-token`, chaves privadas ou `acme.json`.
> O bootstrap gera o `.env` real com senhas alfanuméricas fortes e `chmod 600`.

---

## 1. Fluxo de Branches

```text
feature/* ──PR──> develop ──PR──> main
                     │              │
                     ▼              ▼
              imagem `develop`   imagem `latest`
              deploy automático  Portainer (manual)
```

| Branch | CI/CD | Ambiente |
| :--- | :--- | :--- |
| `feature/*` | Valida compose no PR | — |
| `develop` | Build `develop` + deploy automático | Desenvolvimento/Homologação |
| `main` | Build `latest` (sem deploy) | Produção via **Portainer** |
| tag `v*.*.*` | Build imutável `v1.2.3` (apenas commits da `main`) | Rollback / release |

> O repositório usa `main` como branch de produção (equivalente ao "master").

---

## 2. Visão Geral

| Componente | Arquivo |
| :--- | :--- |
| Compose de desenvolvimento | `infra/compose/docker-compose.dev.yml` |
| Compose de produção | `infra/compose/docker-compose.prod.yml` |
| Dockerfile da API | `services/api/Dockerfile` (contexto `./services/api`) |
| Dockerfile do Web | `apps/web/Dockerfile` (contexto: raiz do monorepo) |
| Overlay TLS wildcard (Cloudflare) | `infra/compose/docker-compose.tls-dns.yml` |
| Config estática do Traefik | Variáveis `TRAEFIK_*` no `infra/compose/docker-compose.prod.yml` (não usar arquivo estático junto) |
| Middlewares do Traefik | `infra/traefik/dynamic.yml` |
| Rotas locais de dev | `infra/traefik/dynamic-dev.yml` |
| Bootstrap do servidor | `infra/scripts/bootstrap-server.sh` |
| Deploy (dev/CLI) | `infra/scripts/deploy.sh` |
| Troca de domínio (DNS + rollback) | `infra/scripts/change-domain.sh` |
| Step-up do console master (`/sistema`) | `infra/scripts/system-step-up.sh` |
| Backup / Restore | `infra/scripts/backup.sh`, `restore.sh`, `test-restore.sh`, `backup-postgres.sh` |
| Runbook Oracle Always Free | [`docs/plan/oracle-always-free.md`](../docs/plan/oracle-always-free.md) |
| Runbook de migração de servidor/DNS | [`docs/plan/migracao-servidor.md`](../docs/plan/migracao-servidor.md) |
| CI/CD | `.github/workflows/pipeline.yml` |

> **Supply chain:** todas as GitHub Actions estão fixadas por **commit SHA completo** (atualizadas via Dependabot), o CI instala `uv==0.13.13` com SHA-256 conferido, `pnpm` em versões exatas (`9.15.9` web / `12.28.0` mobile) e instala dependências somente com lockfile congelado (`--frozen`/`--frozen-lockfile`), sem fallback. O checklist completo de hardening está em [`docs/plan/hardening-producao.md`](../docs/plan/hardening-producao.md).

### Arquitetura de rede

```text
Internet
   │  80/443
┌──▼──────────┐
│   Traefik   │  rede: major_edge
└──┬───────┬──┘
   │       │
┌──▼───┐ ┌─▼────┐
│ web  │ │ api  │  rede: major_edge + major_internal
└──────┘ └─┬────┘
           │
   ┌───────┴────────┬────────────┐
┌──▼───────┐  ┌─────▼─────┐  ┌───────────┐
│ postgres │  │   redis   │  │ seaweedfs │  rede: major_internal
└──────────┘  └───────────┘  └───────────┘
```

- **PostgreSQL e Redis não publicam portas públicas** — acessíveis apenas
  pela rede interna. O **SeaweedFS** (`major_internal` + `major_edge`) expõe
  somente o S3 autenticado em `https://storage.<domínio>` via Traefik (para
  URLs pré-assinadas de anexos no celular/web) e `127.0.0.1:8333` em loopback
  para o backup do host via `rclone`; console, filer e admin não são expostos.
- **Traefik** é o único serviço exposto (80/443).
- API em `api.<domínio>`, Web em `app.<domínio>` e Storage em
  `storage.<domínio>` (S3 privado com assinatura SigV4; acesso anônimo negado).
- `worker` (fila Redis) e `scheduler` (aniversários + automações) ficam apenas
  na rede `major_internal` e sobem junto com a stack (sem cron externo).
- O entrypoint do `seaweedfs` gera o config S3 a partir de `STORAGE_*` e cria o
  bucket privado (`STORAGE_BUCKET`, padrão `major-private`) de forma idempotente
  no startup; API, `worker` e `scheduler` aguardam o healthcheck do serviço
  (`condition: service_healthy`).
- Subdomínio por clínica (`{clinica}.<domínio>`) exige o overlay de TLS wildcard.

> ⚠️ Os nomes de rede (`major_edge`, `major_internal`), volumes e portas 80/443 são fixos.
> **Não rode dev e produção no mesmo host** com estes arquivos — use servidores separados.

---

## 3. Desenvolvimento Local

```bash
cp .env.example .env
docker compose -f infra/compose/docker-compose.dev.yml up -d
```

Sobe Traefik + PostgreSQL 16 (com init do role RLS `major_app`) + Redis 7 + storage S3 local do compose de dev. API e Web rodam no host:

- API: `http://api.major.localhost:8000`
- Painel Web: `http://app.major.localhost:8000`
- Link Público (Slug ou Subdomínio): `http://major.localhost:8000/{clinica}` ou `http://{clinica}.major.localhost:8000`
- Dashboard Traefik: `http://localhost:8081`
- PostgreSQL: `127.0.0.1:5433` (`major` owner p/ migrations DDL | `major_app` com `NOBYPASSRLS` p/ API/workers | `major_system` `NOLOGIN BYPASSRLS` dono das funções `SECURITY DEFINER`)
- Redis: `127.0.0.1:6380`
- Storage S3 local (Prontuários / Pre-signed URLs): endpoint e console definidos no `infra/compose/docker-compose.dev.yml`

Atalhos disponíveis na raiz via `Makefile`: `make dev`, `make down`, `make logs`, `make validate-infra`, `make test`, `make test-security`, `make migrate`.

### Workers em desenvolvimento

Em dev a API roda no host, então o caminho mais simples é rodar os workers no
host contra o PostgreSQL/Redis do compose:

```bash
cd services/api
uv run python -m app.workers.scheduler          # loop periódico (padrão 300s)
uv run python -m app.workers.scheduler --once   # execução única
uv run python -m app.workers.queue              # worker da fila Redis
uv run python -m app.workers.queue --once       # processa um lote e encerra
```

Opcionalmente, o compose de dev define `worker` e `scheduler` no perfil
`workers`, usando a imagem da API (`API_IMAGE`, padrão `major-api:dev`) e os
endereços internos `postgres:5432` / `redis:6379`:

```bash
API_IMAGE=major-api:dev docker compose \
  -f infra/compose/docker-compose.dev.yml --profile workers up -d worker scheduler
```

O scheduler é idempotente, usa lock Redis com TTL e encerra graciosamente em
`SIGINT`/`SIGTERM`. A fila usa chaves `tenant:{tenant_id}:queue:{nome}`,
aplica RLS por tenant, retenta falhas e mantém dead-letter por tenant.

> Em produção, `worker` e `scheduler` não têm `profiles`: sobem junto com a
> stack no Portainer. O `deploy.sh` inclui ambos automaticamente ao subir a API.

---

## 4. Provisionar Servidor Novo

**Pré-requisitos:** Ubuntu/Debian, acesso root via SSH, DNS apontado.

```bash
sudo ./infra/scripts/bootstrap-server.sh \
  --domain major.app \
  --email admin@major.app \
  --repo git@github.com:minha-org/major-studio.git
```

O script é **idempotente** e executa:

1. Instala Docker, Compose plugin, UFW, fail2ban e atualizações automáticas.
2. Configura `/swapfile` de 2 GB (ajustável com `--swap-size`) e tuning de kernel (`vm.swappiness=10`, `vm.overcommit_memory=1`).
3. Cria o usuário de deploy (`major`) e replica a chave SSH autorizada do root.
4. Firewall liberando **apenas** SSH, 80 e 443. Em Oracle Cloud (OCI), detecta
   a instância e adiciona também ACEITE persistente em `iptables` para 80/443
   (as imagens Ubuntu da Oracle mantêm regras próprias além do UFW); ainda é
   obrigatório liberar TCP 22/80/443 no Security List/NSG da VCN.
5. Clona o repositório em `/opt/major-studio`.
6. **Gera `/opt/major-studio/.env` com senhas alfanuméricas** (CSPRNG) para:
   - `POSTGRES_PASSWORD` (owner DDL — 48 chars) e `POSTGRES_APP_PASSWORD` (role `major_app` com `NOBYPASSRLS`, distinto do owner — 48 chars); `POSTGRES_SYSTEM_USER=major_system` é apenas referência para a role `NOLOGIN BYPASSRLS` (sem senha/login) dona das funções `SECURITY DEFINER` da migration `0057`
   - `REDIS_PASSWORD` (48 chars)
   - `JWT_SECRET_KEY`, `APP_SECRET_KEY` e `ENCRYPTION_KEY` (64 chars cada)
   - `INTERNAL_API_TOKEN` (48 chars — obrigatório; sem ele a API usaria um default de dev)
   - `SYSTEM_STEP_UP_SECRET` (64 chars — obrigatório para o step-up token do console master; injetado somente no serviço `api`)
   - `STORAGE_ACCESS_KEY_ID=major_storage` e `STORAGE_SECRET_ACCESS_KEY` (48 chars — credenciais S3 do SeaweedFS interno)
   - `PAYMENT_WEBHOOK_SECRET` (48 chars) e `WHATSAPP_VERIFY_TOKEN` (32 chars)
   - Os valores **não são exibidos** no terminal e o arquivo fica com `chmod 600`.
7. O `.env` gerado já sai com:
   - `APP_ENV=production`, `EMAIL_PROVIDER=smtp` e `EMAIL_FROM=noreply@<domínio>`
   - Storage self-contained: `STORAGE_PROVIDER=s3`, `STORAGE_ENDPOINT=http://seaweedfs:8333`,
     `STORAGE_BUCKET=major-private`, `STORAGE_REGION=us-east-1`
   - WhatsApp Embedded Signup/Tech Provider: `WHATSAPP_ENABLED=true`,
     `WHATSAPP_PROVIDER=meta`, `WHATSAPP_GRAPH_VERSION=v27.0`, `WHATSAPP_APP_ID=`,
     `WHATSAPP_APP_SECRET=`, `WHATSAPP_CONFIG_ID=` (preencher manualmente) e
     `WHATSAPP_VERIFY_TOKEN` gerado. `WHATSAPP_TEST_NUMBER_ENABLED` fica omitido/desligado.
   - `SYSTEM_ADMIN_PASSWORD=` vazio (preencha manualmente para habilitar o console
     master `/sistema`; vazio faz a rota responder `503` — o bootstrap **não** gera
     essa senha para não escondê-la do operador).
   - `SYSTEM_STEP_UP_SECRET` gerado (obrigatório; a API rejeita placeholder em
     produção). O token de step-up é gerado sob demanda no servidor com
     `infra/scripts/system-step-up.sh` (TTL 60s, uso único) e colado no painel
     `/sistema`; o segredo fica só no `.env` (`chmod 600`), nunca em log/git.
   - Runtime com conexão única `DATABASE_URL` (`major_app`, `NOBYPASSRLS`); não
     existe role de login `major_system` nem `SYSTEM_DATABASE_URL`. A URL
     owner/`MIGRATION_DATABASE_URL` fica só no serviço one-off `migrate`.
   - `PAYMENT_PROVIDER=` **vazio**: preencha manualmente com o provedor real;
     `mock` é proibido em produção (o compose e a API falham fechado).
   - `AI_PROVIDER`/`AI_MODEL`/`AI_API_KEY`/`WHISPER_*` vazios: as chaves de IA são
     cadastradas por tenant na UI e não são geradas pelo bootstrap.
8. Instala cron diário de backup (03:15) e de teste mensal de restore (1º
   domingo) em `/etc/cron.d/major-backup`, com suporte a alerta de falha via
   `BACKUP_WEBHOOK_ALERT_URL`.

> Em `.env` gerado por versões anteriores, adicione manualmente (com valores fortes)
> `SYSTEM_STEP_UP_SECRET` (64 chars alfanuméricos), `POSTGRES_APP_PASSWORD`
> distinto de `POSTGRES_PASSWORD`, `POSTGRES_SYSTEM_USER=major_system`,
> `PAYMENT_PROVIDER` real, `INTERNAL_API_TOKEN`, `STORAGE_ACCESS_KEY_ID`
> (ex.: `major_storage`), `STORAGE_SECRET_ACCESS_KEY` e ajuste
> `STORAGE_BUCKET=major-private`, `STORAGE_REGION=us-east-1`,
> `STORAGE_ENDPOINT=http://seaweedfs:8333`, `EMAIL_PROVIDER=smtp`, os campos
> `WHATSAPP_*` atuais e, se for usar o console master, `SYSTEM_ADMIN_PASSWORD`.
> Remova as variáveis obsoletas `POSTGRES_SYSTEM_PASSWORD` e
> `SYSTEM_DATABASE_URL` (não existe mais login `major_system`). Depois rode o
> init idempotente no container Postgres e aplique as migrations (inclui a
> `0057`, que cria as funções `SECURITY DEFINER` e ajusta `major_system` para
> `NOLOGIN BYPASSRLS`; ver `docs/plan/hardening-producao.md` §5).

> O `.env` existente **nunca é sobrescrito**. Para rotacionar segredos, faça manualmente e reinicie os serviços.

### DNS necessário

| Registro | Destino |
| :--- | :--- |
| `api.major.app` | IP do servidor |
| `app.major.app` | IP do servidor |
| `storage.major.app` | IP do servidor (URLs pré-assinadas de anexos no celular/web) |
| `*.major.app` | IP do servidor (opcional, só com overlay wildcard) |

---

## 5. CI/CD (GitHub Actions)

### Secrets — ambiente de desenvolvimento

| Secret | Obrigatório | Descrição |
| :--- | :---: | :--- |
| `DEV_DEPLOY_HOST` | ✅ | IP/host do servidor de desenvolvimento |
| `DEV_DEPLOY_USER` | ✅ | `major` |
| `DEV_DEPLOY_SSH_KEY` | ✅ | Chave **privada** de deploy |
| `DEV_DEPLOY_PORT` | — | Porta SSH (padrão `22`) |
| `DEV_DEPLOY_PATH` | — | Padrão `/opt/major-studio` |
| `DEV_DEPLOY_KNOWN_HOSTS` | recomendado | Host key fixada (evita TOFU) |

Obtenha a host key com `ssh-keyscan -H dev.major.app`.

> Se os secrets `DEV_*` não existirem, o job de deploy é ignorado com aviso — o build continua funcionando.

### Fluxo

| Evento | Ação |
| :--- | :--- |
| PR para `develop`/`main` | Valida os compose files |
| Push em `develop` | Publica `major-api:develop` e `major-web:develop` + deploy no servidor de dev |
| Push em `main` | Publica `major-api:latest` e `major-web:latest` (sem deploy) |
| Tag `v1.2.3` na `main` | Publica imagens imutáveis `v1.2.3` |

Imagens:

```text
ghcr.io/<owner>/major-api:<develop|latest|vX.Y.Z|sha-xxxx>
ghcr.io/<owner>/major-web:<develop|latest|vX.Y.Z|sha-xxxx>
```

As imagens são multi-stage: a API instala dependências com `uv` no builder e
roda `uvicorn` como usuário não-root; o Web roda `pnpm build` com
`API_PROXY_TARGET=http://api:8000` (rewrite das chamadas `/api/v1/*` para a API
na rede interna) e inicia `next start` na porta 3000.

### Acesso ao GHCR

Se os pacotes forem privados:

- **Servidor de dev (CLI):** PAT com `read:packages` em `/opt/major-studio/.ghcr-token` (`chmod 600`).
- **Portainer:** Registries → Add registry → `ghcr.io` com usuário e PAT (`read:packages`).

---

## 6. Produção via Portainer (manual)

A produção **não** é atualizada pelo GitHub Actions. O deploy é manual:

1. Faça merge do PR `develop` → `main` (o pipeline executa os testes e publica as imagens `latest` e, para tags de release `vX.Y.Z` apontando para commit da `main`, as imagens imutáveis `vX.Y.Z`). Na Stack do Portainer use `IMAGE_TAG` com uma tag imutável de release (ex.: `v1.2.3`) ou `sha-<commit>`; `latest` não é mais aceito como default.
2. No Portainer: **Stacks → major → Pull and redeploy** (habilite *Re-pull image*).
3. Caso a release inclua novas migrations, execute o serviço one-off (única
   service com a URL owner/DDL; o runtime não recebe credencial owner):
   `docker compose --env-file /opt/major-studio/.env -f infra/compose/docker-compose.prod.yml --profile migrations run --rm --no-deps migrate`
   (no servidor de `develop`, o `deploy.sh` já executa esse passo automaticamente).

> 🔒 **Segurança do Portainer:** **Nunca** abra as portas `9000`, `8000` ou `9443` do Portainer no firewall público (UFW). Suba o Portainer escutando apenas em loopback (`-p 127.0.0.1:9443:9443`) e acesse via túnel SSH (`ssh -L 9443:127.0.0.1:9443 major@servidor` → `https://localhost:9443`), ou exponha-o atrás do Traefik com HTTPS e rate limit.

### Configuração da Stack no Portainer

| Campo | Valor |
| :--- | :--- |
| Build method | **Repository** |
| Repository | `https://github.com/<org>/major` |
| Branch | `main` |
| Compose path | `infra/compose/docker-compose.prod.yml` |
| Environment variables | copiar de `/opt/major-studio/.env` |

Variáveis obrigatórias na stack: `DOMAIN_BASE`, `ACME_EMAIL`, `API_IMAGE`, `WEB_IMAGE`, `IMAGE_TAG=<tag imutável da release, ex.: v1.2.3; nunca latest>`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD` (distinta do owner), `POSTGRES_SYSTEM_USER` (`NOLOGIN`, sem senha), `DATABASE_URL` (`major_app`), `MIGRATION_DATABASE_URL` (owner, usada só pelo `migrate`), `SYSTEM_STEP_UP_SECRET` (só API), `REDIS_PASSWORD`, `REDIS_URL`, `APP_SECRET_KEY`, `JWT_SECRET_KEY`, `ENCRYPTION_KEY`, `INTERNAL_API_TOKEN`, `PAYMENT_PROVIDER` (real; mock proibido), `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY`.

| Variável | Default / origem | Observação |
| :--- | :--- | :--- |
| `WEB_BASE_URL` | Compose: `https://app.${DOMAIN_BASE}` | Links de convite/redefinição da API; não precisa declarar no `.env`. |
| `INTERNAL_API_TOKEN` | Obrigatório; bootstrap gera 48 chars | Header `X-Internal-Token` dos endpoints internos e bypass de criação controlada de tenant; nunca use o default de dev. |
| `PUBLIC_SIGNUP_ENABLED` | Compose: `${PUBLIC_SIGNUP_ENABLED:-false}` | Em produção fica `false` (cadastro público fechado). Para criar clínica controladamente use `POST /api/v1/tenants` com `X-Internal-Token` ou ligue temporariamente. |
| `EMAIL_PROVIDER` | Compose: `${EMAIL_PROVIDER:-smtp}` | `.env`/bootstrap usam `smtp`; preencha `SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD` para envio real. `EMAIL_FROM` default `noreply@${DOMAIN_BASE}`. |
| `SYSTEM_ADMIN_PASSWORD` | Opcional (vazio) | Preencha manualmente para habilitar o console master `/sistema`; vazio = `503`. Não é gerada. |
| `SYSTEM_STEP_UP_SECRET` | Obrigatório; bootstrap gera 64 chars | Segredo HMAC do step-up token do console master (`X-System-Step-Up-Token`, TTL 60s, uso único). Injetado **somente** no serviço `api`; a API rejeita placeholder em produção. Nunca logue/comite. |
| `WHATSAPP_*` | `ENABLED=true`, `PROVIDER=meta`, `GRAPH_VERSION=v27.0` | Preencha `WHATSAPP_APP_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_CONFIG_ID`; `WHATSAPP_VERIFY_TOKEN` é gerado. `WHATSAPP_TEST_NUMBER_ENABLED` não é habilitado em produção. |
| `STORAGE_PROVIDER` | `s3` | SeaweedFS interno na rede `major_internal`; bucket criado no startup. |
| `STORAGE_BUCKET` | `major-private` | Pode sobrescrever; o SeaweedFS cria o bucket indicado no startup. |
| `STORAGE_REGION` | `us-east-1` | Região S3/SeaweedFS. |
| `STORAGE_ENDPOINT` | `http://seaweedfs:8333` | Endpoint interno Docker (S3 path-style). Para S3 externo, sobrescreva conforme o provedor. |
| `STORAGE_PUBLIC_ENDPOINT` | Compose: `https://storage.${DOMAIN_BASE}` | Endpoint público SOMENTE para gerar URLs pré-assinadas de anexos (celular/navegador). Para S3 externo, aponte para o endpoint público do provedor. |
| `STORAGE_ACCESS_KEY_ID` / `STORAGE_SECRET_ACCESS_KEY` | Obrigatórios; bootstrap `major_storage` + secret 48 chars | Também configuram as credenciais S3 do SeaweedFS interno. |
| `STORAGE_BACKUP_ENDPOINT` | Opcional (vazio) | Endpoint usado pelos scripts de backup no host; vazio reescreve `http://seaweedfs:8333` → `http://127.0.0.1:8333`. |
| `PAYMENT_PROVIDER` | Obrigatório (sem default) | Provedor real de pagamentos; `mock` é rejeitado pelo compose e pela API em produção. |
| `POSTGRES_APP_PASSWORD` | Obrigatório, distinto do owner | Senha do role de runtime `major_app` (`NOSUPERUSER + NOBYPASSRLS`); o init aborta se ausente/igual ao owner. |
| `POSTGRES_SYSTEM_USER` | `major_system` | Role `NOLOGIN BYPASSRLS` (sem senha/login), dona das funções `SECURITY DEFINER` da migration `0057`; usada pelo console master e workers via `major_app`/`DATABASE_URL`. Não existe `SYSTEM_DATABASE_URL` nem senha de sistema. |
| `AI_*` / `WHISPER_*` | Vazios | Chaves de IA são configuradas por tenant na UI; não são geradas. |

> O compose de produção usa **variáveis de ambiente explícitas** (sem `env_file`), justamente para funcionar com o editor de variáveis do Portainer.
> O serviço `web` recebe `INTERNAL_API_URL=http://api:8000` e `API_PROXY_TARGET=http://api:8000` para o proxy SSR/Route Handlers na rede Docker.
> O `worker` (fila Redis, incluindo o webhook `whatsapp.inbound`) e o
> `scheduler` (aniversários/automações) usam a mesma imagem da API, conectam
> somente via `DATABASE_URL` (`major_app`) e sobem junto com a stack. O
> checklist de deploy de produção + liberação Meta está em
> [`docs/plan/whatsapp-tech-provider.md`](../docs/plan/whatsapp-tech-provider.md).

### Console master `/sistema` — step-up token

O console master (`/api/v1/system/*`) exige, além da sessão master
(`SYSTEM_ADMIN_PASSWORD` + `X-System-Token`), um **step-up token** gerado no
terminal do servidor (HMAC-SHA256 com `SYSTEM_STEP_UP_SECRET`, expira em 60s,
uso único via nonce no Redis, header `X-System-Step-Up-Token`):

```bash
cd /opt/major-studio
sudo -u major ./infra/scripts/system-step-up.sh <action> <tenant_uuid> [ttl_seconds]
# Ex.: bloquear um tenant por 60s:
# sudo -u major ./infra/scripts/system-step-up.sh tenant.block <tenant_uuid>
# copie o token exibido e cole no campo de step-up do painel /sistema
```

Ações permitidas: `tenant.profile`, `tenant.billing`, `tenant.payment`,
`tenant.block`, `tenant.unblock`, `tenant.cancel` e `tenant.reactivate`. O
token é vinculado à ação e ao `tenant_uuid` informados; TTL padrão de 60s
(máximo 300s) e uso único. O CLI requer `python3` >= 3.10 no host (instalado
pelo bootstrap).

- O segredo `SYSTEM_STEP_UP_SECRET` fica somente no `.env` do servidor
  (`chmod 600`) e é injetado apenas no serviço `api`; workers, scheduler e
  `migrate` não recebem. A API valida o segredo no startup e falha rápido em
  produção com valor vazio/placeholder/default. Nunca logue, comite ou
  compartilhe o segredo/token.
- O token vale por 60s e só pode ser usado uma vez; se expirar ou já tiver sido
  usado, gere outro. Para rotacionar o segredo, troque no `.env` (e na Stack do
  Portainer) e recrie o serviço `api`.
- Em ambiente existente sem `SYSTEM_STEP_UP_SECRET`, adicione um valor forte
  (64 chars alfanuméricos) ao `.env`, remova as variáveis obsoletas e aplique a
  migration `0057`. Detalhes e escopo de proteção em
  [`docs/plan/hardening-producao.md`](../docs/plan/hardening-producao.md) §5.1.

### TLS wildcard no Portainer

Para `{clinica}.major.app`, use **dois** compose paths na stack (separados por vírgula) ou um `docker-compose.override` no repositório:

```text
infra/compose/docker-compose.prod.yml,infra/compose/docker-compose.tls-dns.yml
```

E adicione `CF_DNS_API_TOKEN` às variáveis da stack.

### Persistência

| Volume | Conteúdo |
| :--- | :--- |
| `major_pgdata` | Banco PostgreSQL |
| `major_redisdata` | Redis (AOF) |
| `major_seaweedfsdata` | SeaweedFS (bucket privado de prontuários/anexos) |
| `major_acmedata` | Certificados Let's Encrypt |

> Recriar a stack no Portainer **não apaga** esses volumes. Não remova volumes sem backup.

---

## 7. Trocar Domínio (Runbook)

O domínio está centralizado em `DOMAIN_BASE`. A troca é simples, mas siga a ordem abaixo para evitar downtime e falha na emissão do certificado.

### 7.1. Antes de trocar

1. **Aponte o DNS novo para o servidor** (antes de qualquer restart):

   | Registro | Destino |
   | :--- | :--- |
   | `<novo-dominio>` | IP do servidor |
   | `app.<novo-dominio>` | IP do servidor |
   | `api.<novo-dominio>` | IP do servidor |
   | `storage.<novo-dominio>` | IP do servidor (URLs pré-assinadas de anexos) |
   | `*.<novo-dominio>` | IP do servidor (só se usar subdomínio por clínica) |

2. Confirme a propagação:

   ```bash
   dig +short app.novo-dominio.com
   dig +short api.novo-dominio.com
   ```

3. (Opcional) Mantenha o domínio antigo ativo durante a transição, adicionando um router extra no Traefik. Isso evita downtime até validar o novo.

### 7.2. Troca automatizada (recomendado)

```bash
./infra/scripts/change-domain.sh novo-dominio.com \
  --email admin@novo-dominio.com \
  --email-from noreply@novo-dominio.com
```

O script:

1. Valida o formato do domínio.
2. Resolve `novo-dominio`, `app.` e `api.` e compara com o IP público do servidor (ou com `--expect-ip`).
3. Pede confirmação (`TROCAR`).
4. Faz backup do `.env` (`chmod 600`) e atualiza `DOMAIN_BASE`, `ACME_EMAIL` e `EMAIL_FROM`.
5. Valida o compose e recria Traefik, API e Web.
6. **Restaura o `.env` automaticamente** se qualquer passo falhar.

Flags úteis:

| Flag | Uso |
| :--- | :--- |
| `--expect-ip <ip>` | Valida o DNS contra um IP específico (útil atrás de proxy/CDN) |
| `--skip-dns-check` | Pula a validação (use apenas se souber o que está fazendo) |
| `--no-restart` | Apenas atualiza o `.env` (produção via Portainer) |
| `--yes` | Não pede confirmação |

> **Produção via Portainer:** use `--no-restart` e atualize `DOMAIN_BASE`/`ACME_EMAIL` nas Environment Variables da Stack, depois **Pull and redeploy**.

### 7.3. Troca manual

```bash
# 1. Edite o .env
DOMAIN_BASE=novo-dominio.com
ACME_EMAIL=admin@novo-dominio.com
EMAIL_FROM=noreply@novo-dominio.com

# 2. Recrie os serviços com as novas labels
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml up -d traefik api web
```

### 7.4. Verificação

```bash
curl -I https://app.novo-dominio.com
curl -I https://api.novo-dominio.com
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml logs -f traefik | grep -i acme
```

### 7.5. O que NÃO muda sozinho

- **`NEXT_PUBLIC_*`**: são embutidas no **build** do Next.js. Se o front usa `NEXT_PUBLIC_API_URL`, é necessário **rebuildar a imagem Web** com o novo valor (ou migrar para proxy `/api`/runtime config).
- **Integrações externas**: atualize webhooks do WhatsApp e do gateway Pix, redirect URIs de OAuth/SSO, CORS da API e deep links/configuração do App Mobile.
- **Certificados antigos**: permanecem no volume `major_acmedata` (inofensivos). Para limpar, pare a stack e remova o volume.
- **E-mail**: se `EMAIL_FROM` não for atualizado, mensagens continuam saindo com o domínio antigo.

### 7.6. Rollback

```bash
# Restaura o .env anterior e recria os serviços
cp -p .env.bak.<timestamp> .env
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml up -d traefik api web
```

> **DNS gratuito + wildcard:** com `sslip.io`/`duckdns.org` o HTTPS por slug funciona, mas **subdomínio por clínica** (`clinica.dominio`) exige certificado wildcard via **DNS Challenge** (ex.: Cloudflare + overlay `docker-compose.tls-dns.yml`).

---

## 8. Deploy Manual (desenvolvimento / CLI)

```bash
cd /opt/major-studio
IMAGE_TAG=develop SERVICES="api web" ./infra/scripts/deploy.sh
```

O script:

1. Faz `git pull --ff-only` (desative com `AUTO_PULL=0`).
2. Faz login no GHCR (se houver token).
3. Baixa as imagens da tag informada.
4. Sobe os serviços com `--remove-orphans`.
5. Aguarda **healthcheck** (até 4 min); em falha, imprime logs e sai com erro.
6. Remove imagens antigas (> 7 dias).

> Ao subir `api`, o script adiciona automaticamente `worker` e `scheduler`
> quando definidos no compose, garantindo aniversários/automações e fila
> ativos sem cron externo.

Com overlay de TLS wildcard:

```bash
COMPOSE_FILES="infra/compose/docker-compose.prod.yml:infra/compose/docker-compose.tls-dns.yml" \
IMAGE_TAG=develop ./infra/scripts/deploy.sh
```

---

## 9. Backup e Restore

A estratégia de backup **100% dos dados** (base + storage + segredos) está
documentada em [`docs/plan/backup.md`](../docs/plan/backup.md). Resumo:

| Script | Ação |
| :--- | :--- |
| `infra/scripts/backup.sh` | Backup integral (`--full`, padrão): dump + storage/anexos + restic offsite + retenção + check; `--db-only` só base |
| `infra/scripts/backup-postgres.sh` | Dump **só da base** (uso manual; não inclui anexos) |
| `infra/scripts/backup-package.sh` | Gera pacote `.tar` integral portátil (`--full`, padrão: base + `storage-snapshot`/anexos) ou `--db-only` (só base) no servidor |
| `infra/scripts/backup-to-local.sh` | Baixa o pacote (`--full` padrão ou `--db-only`) para a máquina local via SSH (com SHA-256 + sidecar `.sha256` 600) |
| `infra/scripts/restore-package.sh` | Valida SHA-256/membros do `.tar` e restaura (integral restaura anexos; falha antes de dropar se storage não configurado; `--neutralize` só com pacote `--db-only`; reaplica ACLs) |
| `infra/scripts/restore-from-local.sh` | Confere SHA-256 local, envia com staging 700/arquivo 600 e restaura no nó via SSH |
| `infra/scripts/sanitize-db.py` | Anonimiza/apaga PII (inclui `fiscal_invoices.payload` e textos livres) com verificação transacional |
| `infra/scripts/restore.sh` | Restore guiado (base + storage) a partir do restic |
| `infra/scripts/test-restore.sh` | Teste mensal de restore num PostgreSQL efêmero |

### Pré-requisitos

- `restic` e `rclone` instalados (o `bootstrap-server.sh` instala).
- Imagens GHCR publicadas em **multi-arquitetura (`linux/amd64` + `linux/arm64`)**
  pelo pipeline — necessário para Oracle Always Free ARM (Ampere A1).
- `/root/.restic-env` (chmod 600) com `RESTIC_REPOSITORY`, `RESTIC_PASSWORD` e
  as credenciais S3 do bucket de backup — veja `infra/scripts/restic-env.example`.
  **Guarde a senha do restic e as chaves do bucket em cofre externo**; sem elas
  o backup criptografado não é recuperável em perda do servidor.

```bash
sudo install -m 600 infra/scripts/restic-env.example /root/.restic-env
sudo nano /root/.restic-env
source /root/.restic-env && restic init   # uma única vez
```

### Backup manual

```bash
sudo -i ./infra/scripts/backup.sh             # --full: base + anexos
sudo -i ./infra/scripts/backup.sh --full      # explícito
sudo -i ./infra/scripts/backup.sh --db-only   # só base (sem anexos)
sudo -i ./infra/scripts/test-restore.sh       # valida restore do dump + anexos do snapshot
```

- **Dump do PostgreSQL não contém anexos**: os anexos dos prontuários só entram no `backup.sh --full` (ou no pacote `.tar` `backup-package.sh --full`, equivalente ao zip integral) via `storage-snapshot/`. O `backup.sh --full` falha se o storage não estiver configurado.
- Para pacote integral sob demanda: `backup-package.sh --full` (padrão) / `backup-to-local.sh prod-1 --full`; só base: `--db-only`. `restore-package.sh` restaura anexos quando `storage-snapshot` está no pacote e falha antes de dropar a base se o storage não estiver configurado. `restore.sh` exige `--allow-db-only` para restaurar snapshot só de base.
- Dump validado (`pg_restore --list`) em `backups/postgres/major-<ts>.dump`.
- Snapshot do bucket de storage (prontuários/anexos) via `rclone sync` (falha se o storage não estiver configurado; `SKIP_STORAGE_BACKUP=1` só em dev).
- Snapshot restic (criptografado) de dump + storage + `.env` + **`infra/` completo** (compose, Traefik, SeaweedFS, scripts, init SQL) + `Makefile`.
- Retenção: 7 diários / 4 semanais / 6 mensais; `restic check` e amostragem de dados aos domingos; confirma o snapshot no repo offsite.
- `test-restore.sh` restaura o dump em PostgreSQL efêmero, valida contagens e confere `.env`, `infra/` e `storage-snapshot` no snapshot.
- Alerta de falha via `BACKUP_WEBHOOK_ALERT_URL` e ping do `BACKUP_HEALTHCHECK_URL`.
- Redis (sessões/locks/fila/cache) não é backup de dados de negócio; banco + storage + `.env` são a fonte da verdade.

> **SeaweedFS self-contained e backup no host:** a API acessa o SeaweedFS por
> `STORAGE_ENDPOINT=http://seaweedfs:8333` na rede interna, enquanto o `backup.sh`
> (e `backup-package.sh`/restore) roda no host. O serviço SeaweedFS publica apenas
> `127.0.0.1:8333` em loopback para esse fim; `common.sh` reescreve
> automaticamente endpoints `seaweedfs` do Docker para `127.0.0.1`, e
> `STORAGE_BACKUP_ENDPOINT` pode sobrescrever o endereço. Endpoints S3 externos
> são usados diretamente, sem rewrite. O bucket é criado no startup pelo
> entrypoint do `seaweedfs` (verifique os logs do serviço se necessário).

O cron diário (03:15) e o teste mensal de restore (1º domingo) são instalados
pelo bootstrap e rodam como root; acompanhe `/var/log/major-backup.log` e
`/var/log/major-test-restore.log`.

### Restore

```bash
sudo -i ./infra/scripts/restore.sh            # último snapshot deste host
sudo -i ./infra/scripts/restore.sh <snapshot> # snapshot específico
sudo RESTORE_TAG=host-antigo ./infra/scripts/restore.sh latest --yes  # servidor novo
```

Faz dump de segurança do estado atual, para os serviços de aplicação, recria a
base, restaura o storage e sobe tudo de volta. Exige digitar `RESTAURAR`.

> **Backup que nunca foi restaurado não é backup.** O bootstrap instala o teste
> mensal (`test-restore.sh`), mas valide também um restore real e siga os
> runbooks [`docs/plan/backup.md`](../docs/plan/backup.md) e
> [`docs/plan/migracao-servidor.md`](../docs/plan/migracao-servidor.md).

> Em produção via Portainer, o backup roda no servidor (cron) ou manualmente via SSH.

---

## 10. Operação e Troubleshooting

```bash
# Status
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml ps

# Logs
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml logs -f --tail=100 api

# Reiniciar um serviço
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml restart api

# Validar configuração
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml config -q
```

| Sintoma | Verificação |
| :--- | :--- |
| Certificado não emitido | DNS aponta para o servidor? Portas 80/443 abertas? Logs do Traefik. |
| Traefik não descobre containers / `client version 1.24 is too old. Minimum supported API version is 1.40` | Docker Engine 29+ exige API >= 1.40; Traefik precisa ser >= v3.6.1 (o compose já fixa v3.8.0). Recrie o serviço: `docker compose ... up -d --force-recreate traefik`. |
| `Router uses a nonexistent certificate resolver certificateResolver=le` | Config estática do Traefik está sendo lida de arquivo (`traefik.yml`), o que faz o Traefik ignorar todas as env vars `TRAEFIK_*` (incluindo `le`/`ledns`). Remova o mount do `traefik.yml` e recrie o Traefik; a config estática agora fica só nas env vars do compose. |
| `502 Bad Gateway` | Container `api`/`web` saudável? Rota/label correta? |
| `permission denied` no Docker | Usuário precisa reconectar após entrar no grupo `docker`. |
| Wildcard TLS falhando | Overlay aplicado? `CF_DNS_API_TOKEN` válido? |
| Portainer não puxa imagem | Registry `ghcr.io` configurado? Pacote privado exige PAT. |
| Banco não sobe | Permissões do volume `major_pgdata` e senha nas variáveis da stack. |
| Aniversários/automações não rodam | `scheduler` está `running`? Logs do `scheduler` e `SCHEDULER_JOBS`/`SCHEDULER_INTERVAL_SECONDS`. |
| Jobs acumulando na fila | `worker` está `running` e conectado ao Redis? Logs do `worker` e chaves `tenant:*:queue:*`. |
| Webhook WhatsApp `403`/`503`/`500` | `WHATSAPP_APP_SECRET`/assinatura `X-Hub-Signature-256`, `WHATSAPP_VERIFY_TOKEN` (GET challenge) e Redis/fila disponíveis; em `503` a Meta reenvia e o dedupe evita duplicar. |
| WhatsApp não responde após webhook `200` | `worker` está `running`? Há job na fila/dead-letter do tenant? Cliente com opt-in/pausa? Janela 24h fechada exige template aprovado configurado na régua. |
| API não sobe / SeaweedFS | `seaweedfs` saudável em `/readyz`? Credenciais `STORAGE_ACCESS_KEY_ID`/`STORAGE_SECRET_ACCESS_KEY` presentes? Logs do `seaweedfs` sem erro de config/bucket? |
| Upload/anexo falha | DNS `storage.<domínio>` aponta para o servidor? Certificado em `https://storage.<domínio>` válido? Bucket `STORAGE_BUCKET` criado no startup do `seaweedfs`? `STORAGE_ENDPOINT` interno e `STORAGE_PUBLIC_ENDPOINT` público corretos? O Traefik precisa preservar o header `Host` (padrão) para a assinatura SigV4. |
| E-mails de convite/redefinição não chegam | `EMAIL_PROVIDER=smtp`, `SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD` preenchidos e `EMAIL_FROM` válido? |
| Console `/sistema` retorna 503 | `SYSTEM_ADMIN_PASSWORD` está vazio? Preencha manualmente no `.env` e recrie a API. |
| Console `/sistema` retorna 401/403 no step-up | Token expirado (>60s), já consumido (uso único), de outra ação/tenant ou ausente. Gere novo com `sudo -u major ./infra/scripts/system-step-up.sh <action> <tenant_uuid>`; confirme `SYSTEM_STEP_UP_SECRET` no `.env` da API e o header `X-System-Step-Up-Token`. |

---

## 11. Checklist de Segurança

Checklist completo, com comandos e evidências: [`docs/plan/hardening-producao.md`](../docs/plan/hardening-producao.md).

- [ ] Apenas 80/443 públicos no firewall/cloud; SSH (22) **restrito** a IPs administrativos (UFW + Security List/NSG).
- [ ] PostgreSQL e Redis sem portas publicadas; SeaweedFS apenas em `127.0.0.1:8333` (loopback), sem console/filer/admin expostos.
- [ ] Portainer somente em loopback (`127.0.0.1:9443`) e acesso via túnel SSH; portas 9000/8000/9443 nunca públicas.
- [ ] `.env` e `.ghcr-token` com `chmod 600`; backups/pacotes `.tar`/`.sha256`/dumps com 600 e diretórios 700.
- [ ] `acme` em volume nomeado e fora do git; TLS >=1.2, HSTS e headers aplicados a API/web/storage.
- [ ] Limites de corpo no Traefik (`api-body-limit` 1 MiB / upload 12 MiB) e rate limits ativos.
- [ ] Branches `main`/`develop` protegidas (PR, review, checks), tag protection em `v*.*.*` e Actions fixadas por SHA completo.
- [ ] `DEV_DEPLOY_KNOWN_HOSTS` configurado (sem TOFU).
- [ ] Roles separadas (`major` owner só em `migrate`, `major_app` `NOBYPASSRLS` único login de runtime, `major_system` `NOLOGIN BYPASSRLS` dono das funções `SECURITY DEFINER` da migration `0057`, sem senha/login) e `PAYMENT_PROVIDER` real (mock proibido).
- [ ] `SYSTEM_STEP_UP_SECRET` gerado (64 chars), somente no serviço `api` e no `.env` `chmod 600`; console master exige `X-System-Step-Up-Token` válido (60s, uso único) gerado no servidor via `infra/scripts/system-step-up.sh`.
- [ ] Backup diário ativo, integridade por SHA-256, backup offsite testado/restaurado, `--neutralize` somente com pacote `--db-only` e credenciais do restic/bucket guardadas em cofre externo.
- [ ] Em Oracle Cloud, TCP 22 (restrito), 80 e 443 liberados na VCN Security List/NSG e no firewall da instância.
- [ ] Imagens com tag imutável (não usar `latest` em rollback).
- [ ] Atualizações de segurança automáticas habilitadas.
- [ ] Portainer com acesso restrito e registry autenticado.
- [ ] Scans dinâmicos (nmap/TLS/DAST) e pentest/Zero-Leak multi-tenant executados e evidenciados antes de produção.
