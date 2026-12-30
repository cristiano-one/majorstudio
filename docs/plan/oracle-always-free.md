# Oracle Cloud Always Free — Deploy do Major Studio

Guia prático para validar o Major Studio em uma instância **Always Free** da Oracle
Cloud (OCI), com foco em arquitetura ARM, firewall, DNS/TLS, backup e
liberação do WhatsApp.

> O `docker-compose.prod.yml` é portável, mas **não carrega os dados nem os
> segredos**. Para trocar de servidor ou DNS, siga também
> [`migracao-servidor.md`](migracao-servidor.md).

---

## 1. Escolha da instância (atenção ao ARM)

- Prefira **Ampere A1 (aarch64)**: `VM.Standard.A1.Flex`, por exemplo 2–4 OCPU
  e 8–24 GB de RAM (o pool Always Free permite até 4 OCPU / 24 GB).
- As imagens `major-api` e `major-web` são publicadas pelo GitHub Actions em
  **multi-arquitetura (`linux/amd64` + `linux/arm64`)**. Aguarde o pipeline
  gerar as imagens antes do primeiro deploy.
- Evite a instância AMD Micro (`VM.Standard.E2.1.Micro`, ~1 GB RAM): a stack
  completa (PostgreSQL + Redis + SeaweedFS + API + Web + worker + scheduler +
  Traefik) fica apertada e sujeita a OOM.
- Sistema: Ubuntu 22.04 ou 24.04 (ou Debian).
- Disco: boot volume de 50 GB já atende a validação; o Always Free permite até
  200 GB de block storage no total. Para produção, considere um block volume
  separado montado em `/opt/major-studio/backups` (ver seção 6).
- **Reserve o IP público** (Reserved Public IP) para não mudar o DNS se a
  instância for reiniciada/re criada. Se não reservar, mantenha o TTL do DNS
  baixo (ex.: 300 s) e esteja pronto para atualizar os registros A.
- Always Free não tem SLA e instâncias ociosas podem ser recuperadas pela
  Oracle. Por isso o **backup offsite** e o runbook de migração são
  obrigatórios — não confie só no disco da instância.

## 2. Rede e firewall (VCN + SO)

1. Na VCN/Subnet pública, libere no **Security List / NSG**:
   - TCP **22** (SSH) somente do seu IP/escritório, se possível;
   - TCP **80** e **443** de `0.0.0.0/0` (Let's Encrypt HTTP-01 + web/API);
   - saída (egress) liberada para internet (GHCR, Let's Encrypt, Meta, SMTP,
     S3/restic).
2. A imagem Ubuntu da Oracle costuma manter regras `iptables` persistentes que
   bloqueiam 80/443 mesmo com `ufw` habilitado. O
   `infra/scripts/bootstrap-server.sh` detecta OCI e adiciona ACEITE para
   80/443 no `INPUT` (persistindo com `netfilter-persistent`/`iptables-save`).
   Se as portas ainda não responderem, confira:
   ```bash
   sudo iptables -L INPUT -n --line-numbers
   sudo ufw status verbose
   ```
   e se necessário rode manualmente os ACEITE e o `netfilter-persistent save`.
3. Teste de fora do servidor:
   ```bash
   curl -I http://SEU_IP
   ```
   (antes do TLS, a resposta pode ser redirecionamento/404 do Traefik; o
   importante é a porta 80 não ficar em timeout).

## 3. DNS e TLS

- Registros A apontando para o **IP público reservado**:
  - `<dominio>` → apex (landing/link público por slug);
  - `app.<dominio>` → painel;
  - `api.<dominio>` → API/webhook Meta;
  - `storage.<dominio>` → S3 privado do SeaweedFS (URLs pré-assinadas de
    anexos no celular/web);
  - opcional `*.<dominio>` → subdomínio por clínica (exige o overlay
    `docker-compose.tls-dns.yml` e `CF_DNS_API_TOKEN` com `DNS:Edit` no
    Cloudflare; sem wildcard, os links por slug em `<dominio>` funcionam).
- Deixe o TTL baixo (300 s) durante a validação/migração.
- O Traefik emite certificados Let's Encrypt automaticamente após o DNS
  apontar para o servidor e as portas 80/443 estarem abertas. Não use
  `ngrok`/`trycloudflare` como URL de produção na Meta.

## 4. Bootstrap e `.env`

```bash
# no servidor, como root
sudo ./infra/scripts/bootstrap-server.sh \
  --domain SEU_DOMINIO \
  --email SEU_EMAIL \
  --repo git@github.com:cristiano-one/majorstudio.git
```

O bootstrap instala Docker/Compose, UFW/fail2ban, swap, `restic`/`rclone`,
clona o repo em `/opt/major-studio`, gera segredos (`POSTGRES_PASSWORD`,
`POSTGRES_APP_PASSWORD`, `SYSTEM_STEP_UP_SECRET`, `REDIS_*`, `JWT_*`,
`ENCRYPTION_KEY`, `INTERNAL_API_TOKEN`, `STORAGE_*`, `WHATSAPP_VERIFY_TOKEN`),
cria o template `/root/.restic-env` e instala os crons de **backup diário
(03:15)** e **teste de restore mensal**. O runtime (API/worker/scheduler) usa
somente `DATABASE_URL` (`major_app`, `NOBYPASSRLS`); `major_system` é
`NOLOGIN BYPASSRLS` (sem senha/login), dono das funções `SECURITY DEFINER` da
migration `0057`.

Depois preencha manualmente em `/opt/major-studio/.env` (nunca no Git):
- `WHATSAPP_APP_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_CONFIG_ID` (e confira
  `WHATSAPP_ENABLED=true`, `WHATSAPP_PROVIDER=meta`,
  `WHATSAPP_VERIFY_TOKEN`).
- `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` (`EMAIL_PROVIDER=smtp` já vem
  ativo; a Oracle bloqueia saída na porta 25 — use 587/465 do provedor).
- `SYSTEM_ADMIN_PASSWORD` se for usar o console `/sistema` (senão fica 503);
  o step-up token do console é gerado no servidor com
  `sudo -u major ./infra/scripts/system-step-up.sh <action> <tenant_uuid>`
  (padrão 60s, uso único, vinculado à ação/tenant) e colado no painel —
  `SYSTEM_STEP_UP_SECRET` já vem gerado pelo bootstrap e nunca deve ir para
  log/git.
- Opcional: `SENTRY_DSN`, `BACKUP_WEBHOOK_ALERT_URL`,
  `BACKUP_HEALTHCHECK_URL`, `STORAGE_BACKUP_ENDPOINT`.

Se o `.env` já existir, o bootstrap **não o sobrescreve**. Em uma instância já
provisionada, acrescente as variáveis novas obrigatórias (incluindo
`SYSTEM_STEP_UP_SECRET` forte com 64 chars alfanuméricos, `POSTGRES_APP_PASSWORD`
distinto e `POSTGRES_SYSTEM_USER=major_system` sem senha; remova
`POSTGRES_SYSTEM_PASSWORD`/`SYSTEM_DATABASE_URL`) e aplique a migration `0057`
(ver `infra/.env.prod.example` e `docs/plan/hardening-producao.md` §5).

### GHCR privado

Se as imagens no GHCR forem privadas, crie um PAT `read:packages` e salve:

```bash
install -m 600 /dev/null /opt/major-studio/.ghcr-token
sudo nano /opt/major-studio/.ghcr-token
```

## 5. Subir a stack

Via CLI (recomendado para o primeiro deploy):

```bash
sudo -u major bash /opt/major-studio/infra/scripts/deploy.sh
```

Ou via Portainer (acesso só por túnel SSH/loopback), com a Stack apontando para
`infra/compose/docker-compose.prod.yml` no branch `main`, variáveis copiadas do
`.env`, e **Pull and redeploy**. Em produção as migrations rodam no serviço
one-off `migrate` (única service com `MIGRATION_DATABASE_URL` owner):
`docker compose --env-file .env -f infra/compose/docker-compose.prod.yml --profile migrations run --rm --no-deps migrate`;
confirme `alembic heads` igual à head atual aplicada (inclui a `0057` com
funções `SECURITY DEFINER` e `major_system NOLOGIN BYPASSRLS`). As mutações
sensíveis do console master `/sistema` exigem step-up token gerado no servidor
via `infra/scripts/system-step-up.sh <action> <tenant_uuid>` (TTL padrão 60s,
uso único, vinculado à ação/tenant).

Valide:

```bash
cd /opt/major-studio
sudo docker compose --env-file .env -f infra/compose/docker-compose.prod.yml ps
curl -fsS https://api.SEU_DOMINIO/health
curl -I https://app.SEU_DOMINIO
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml logs --tail=100 traefik api worker
```

Serviços esperados saudáveis: `traefik`, `postgres`, `redis`, `seaweedfs`,
`api`, `web`, `worker`, `scheduler`.

## 6. Backup interno + externo (obrigatório antes dos primeiros clientes)

O backup completo usa:
- **PostgreSQL** (`pg_dump -Fc` validado) → local `backups/postgres/`;
- **SeaweedFS/S3** (prontuários/anexos) → `rclone sync` para
  `backups/storage-snapshot/`;
- **`.env` + `infra/` completa** (compose, Traefik, SeaweedFS, scripts, init SQL);
- **restic criptografado offsite** para bucket S3-compatible externo
  (Cloudflare R2, Backblaze B2, AWS S3, Oracle Object Storage S3-compatible
  etc.).
- Redis **não é backup de dados de negócio** (sessões, locks, fila/dedupe e
  caches são voláteis; o banco e o storage são a fonte da verdade).

Para ativar o offsite:

1. Crie o bucket externo e um par de chaves com permissão de leitura/escrita
   (não use o mesmo bucket do SeaweedFS interno).
2. Preencha `/root/.restic-env` (`chmod 600`) com `RESTIC_REPOSITORY`,
   `RESTIC_PASSWORD`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`.
3. **Guarde `RESTIC_PASSWORD` e as credenciais em um cofre/senhas fora do
   servidor.** Sem elas o backup criptografado é irrecuperável.
4. Inicialize e valide:
   ```bash
   sudo source /root/.restic-env && restic init
   sudo -i /opt/major-studio/infra/scripts/backup.sh
   sudo -i /opt/major-studio/infra/scripts/test-restore.sh
   ```
5. O `test-restore.sh` baixa o último snapshot, restaura o dump em PostgreSQL
   efêmero, valida contagens e confere a presença de `.env`, `infra/` e
   `storage-snapshot`. Faça também uma validação manual de login + download de
   um anexo após o primeiro backup.
6. Se quiser disco separado para backups locais, monte um block volume em
   `/opt/major-studio/backups` (ou ajuste `BACKUP_DIR`); o offsite continua sendo
   obrigatório.

Detalhes completos: [`backup.md`](backup.md).

## 7. App mobile (opcional para validação)

O servidor hospeda a API (`https://api.<domínio>`), o storage
(`https://storage.<domínio>`) e o web/PWA (`https://app.<domínio>`), mas **não
hospeda o binário nativo**:
- Android: `EAS Build` perfil `preview` gera APK interno; pode ser distribuído
  por link/Play Store;
- iOS: TestFlight/App Store (conta Apple Developer);
- o app precisa ser buildado com `EXPO_PUBLIC_API_URL=https://api.<domínio>`;
- para validação rápida no celular, use o PWA em `https://app.<domínio>` ou
  Expo Go apontando para a API pública.
- detalhes em [`apps/mobile/README.md`](../../apps/mobile/README.md).

## 8. WhatsApp/Meta em produção

- Callback URL na Meta: `https://api.SEU_DOMINIO/api/v1/whatsapp/webhook`.
- Verify token = `WHATSAPP_VERIFY_TOKEN`; App Secret = `WHATSAPP_APP_SECRET`.
- Inscreva `messages` e `account_update`; valide o GET de challenge pelo curl
  e um POST real (deve retornar `200` e gerar job na fila; o worker processa).
- Depois do app Live/Business Verification/Tech Provider/App Review, conecte o
  número em **Configurações → WhatsApp** e configure os templates aprovados nas
  réguas de automação (`meta_template_name`, `meta_template_language`,
  `meta_template_params`).
- Consentimento: novos clientes nascem com `whatsapp_opt_in=false`; marque no
  painel quem consentiu; respostas `PARAR`/`SAIR`/`STOP` fazem opt-out
  automático e auditado.

Checklist completo: [`whatsapp-tech-provider.md`](whatsapp-tech-provider.md)
(seção 8).

## 9. Checklist final antes de abrir para clientes

- [ ] Instância ARM escolhida (ou AMD Micro ciente das limitações), IP público
      reservado, VCN Security List + iptables liberando 22/80/443.
- [ ] DNS (`dominio`, `app`, `api`, `storage`) apontando para o IP; HTTPS
      válido nos domínios; `curl https://api.../health` = 200.
- [ ] `.env` real com segredos fortes; `ENCRYPTION_KEY` guardado em cofre
      externo; `.env` / `.ghcr-token` / `/root/.restic-env` com `chmod 600`.
- [ ] Stack sobe com `traefik`, `postgres`, `redis`, `seaweedfs`, `api`, `web`,
      `worker`, `scheduler` saudáveis; migrations aplicadas.
- [ ] `/root/.restic-env` com bucket externo; `restic init` feito; primeiro
      `backup.sh` e `test-restore.sh` verdes; credenciais do restic guardadas
      fora do servidor; crons diário/mensal ativos.
- [ ] SMTP testado (recuperação de senha/convite) — lembrar bloqueio da porta
      25 na Oracle.
- [ ] Meta: Callback URL/verify token/App Secret configurados, webhook GET/POST
      validados, App Live/verificações/templates conforme seção 8 do guia.
- [ ] Firewall: apenas 22 (restrito), 80 e 443; Portainer nunca exposto
      publicamente; senha SSH desabilitada (chaves apenas) se possível.
- [ ] Alertas: orçamento/limites na Oracle, healthchecks do backup, monitorar
      disco (`df -h`), logs (`docker compose logs`) e qualidade do número
      WhatsApp.
- [ ] `PAYMENT_PROVIDER` real configurado (mock é proibido em produção); role
      `major_app` (`NOBYPASSRLS`) como único login de runtime, `major_system`
      `NOLOGIN BYPASSRLS` (sem senha/login; dono das funções `SECURITY DEFINER`
      da migration `0057`) e URL owner só no `migrate`.
- [ ] `SYSTEM_STEP_UP_SECRET` gerado (somente no serviço `api` e no `.env`
      `chmod 600`); step-up do console `/sistema` validado com
      `infra/scripts/system-step-up.sh` (60s, uso único); migration `0057`
      aplicada.
- [ ] Testar restore/migração pelo menos uma vez em ambiente de homologação
      ([`migracao-servidor.md`](migracao-servidor.md)).
