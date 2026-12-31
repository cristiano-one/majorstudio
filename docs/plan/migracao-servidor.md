# Troca de servidor / DNS — Major Studio

Guia para mover o Major Studio de uma VPS para outra com o mínimo de indisponibilidade
e **sem perder dados criptografados**.

## 1. Conceito: o que o docker-compose faz e o que ele NÃO faz

O `docker-compose.prod.yml` + imagens do GHCR deixam a stack portável:
`api`, `web`, `worker`, `scheduler`, `postgres`, `redis`, `seaweedfs` e
`traefik` sobem em qualquer host Linux/amd64 ou arm64 com o `.env` correto, e o
domínio é lido em runtime (`DOMAIN_BASE`) para labels do Traefik, URLs públicas
e proxy interno do web.

Mas **o compose não contém dados nem segredos**:
- dados relacionais ficam no volume nomeado `major_pgdata`;
- anexos/prontuários ficam no volume `major_seaweedfsdata` (e são copiados via
  S3/SeaweedFS para o backup);
- `.env` contém `ENCRYPTION_KEY`, `JWT_SECRET_KEY`, `APP_SECRET_KEY`, senhas do
  Postgres/Redis e credenciais — **sem o mesmo `ENCRYPTION_KEY`, notas,
  prontuários e tokens antigos são ilegíveis**;
- certificados TLS ficam em `major_acmedata` e podem ser reemitidos pelo Traefik
  no servidor novo (não precisa copiar);
- `/root/.restic-env` (criptografia/credenciais do backup) deve estar no cofre
  externo de senhas, não só no servidor antigo.

Resumo do que levar:

| Item | Onde está | Como levar |
| :--- | :--- | :--- |
| Código/imagens | Git + GHCR | `git clone` + deploy/pull no novo servidor |
| Banco PostgreSQL | volume `major_pgdata` | backup restic / `backup.sh` / `restore.sh` |
| Storage/prontuários | volume `major_seaweedfsdata` | snapshot S3 no backup / `rclone sync` |
| `.env` | `/opt/major-studio/.env` | backup restic e cópia segura (cofre) |
| Configs infra | `infra/` | Git + backup restic (inclui Traefik/SeaweedFS/scripts) |
| Credenciais do backup | `/root/.restic-env` | cofre/senhas fora do servidor |
| DNS | Registrador/Cloudflare | atualizar A/AAAA para o novo IP |
| Meta/WhatsApp/ SMTP | painéis externos | só muda se o domínio mudar |

> Se o domínio continuar o mesmo e apenas o IP mudar, a Meta continua com a
> mesma Callback URL; se o domínio mudar, atualize Callback URL, Allowed
> domains/Redirect URIs na Meta, links de e-mail/`EMAIL_FROM` e o campo Site.

---

## 2. Antes de qualquer migração: backup validado

No servidor antigo:

```bash
sudo -i /opt/major-studio/infra/scripts/backup.sh --full   # base + anexos
sudo -i /opt/major-studio/infra/scripts/test-restore.sh
```

> Use `--full` (padrão) para migração: o dump sozinho não contém os anexos dos
> prontuários; eles vêm do `storage-snapshot/` (S3/SeaweedFS). O modo
> `--db-only` gera snapshot separado sem anexos.

- Confirme que o snapshot aparece no repositório externo e guarde o ID/tag:
  ```bash
  source /root/.restic-env
  restic snapshots --tag "$(hostname -s)" --latest 3
  ```
- Baixe/guarde em cofre externo o conteúdo de `/root/.restic-env`
  (`RESTIC_PASSWORD` etc.) e uma cópia segura do `/opt/major-studio/.env` (ou saiba
  que o restic o contém criptografado, mas você precisa da senha do restic
  para extraí-lo).
- Reduza o TTL do DNS para 300 s (ou menos) pelo menos 24 h antes.

## 3. Migração para novo servidor — mesmo domínio (recomendado)

1. **Provisionar o novo servidor** seguindo
   [`oracle-always-free.md`](oracle-always-free.md) (ou Ubuntu/Debian com
   Docker). Não aponte o DNS ainda.
2. Rodar o bootstrap no novo servidor com o domínio atual:
   ```bash
   sudo ./infra/scripts/bootstrap-server.sh --domain SEU_DOMINIO --email SEU_EMAIL --repo git@github.com:cristiano-one/majorstudio.git
   ```
3. **Restaurar os segredos antes do primeiro deploy**:
   - copie `/opt/major-studio/.env` do servidor antigo (via transferência segura) para
     `/opt/major-studio/.env` no novo servidor (dono `major`, `chmod 600`);
     **não regenere** `ENCRYPTION_KEY`/`POSTGRES_*`/`JWT_*`/`APP_*`;
   - copie `/root/.restic-env` para `/root/.restic-env` (`chmod 600`).
   - ajuste `API_IMAGE`/`WEB_IMAGE` se o owner do GHCR mudou.
   - atualize o `.env` antigo com as variáveis de hardening:
     `SYSTEM_STEP_UP_SECRET` forte (64 chars alfanuméricos; obrigatório e só
     no serviço `api`), `POSTGRES_APP_PASSWORD` distinto de
     `POSTGRES_PASSWORD`, `POSTGRES_SYSTEM_USER=major_system` (role
     `NOLOGIN BYPASSRLS`, sem senha/login) e `PAYMENT_PROVIDER` real (mock
     proibido em produção). Remova as variáveis obsoletas
     `POSTGRES_SYSTEM_PASSWORD` e `SYSTEM_DATABASE_URL` (não existe mais role
     de login `major_system`). Em volume PostgreSQL existente, rode o init
     idempotente e aplique as migrations (inclui a `0057`, funções
     `SECURITY DEFINER` + `major_system NOLOGIN BYPASSRLS`; ver
     [`hardening-producao.md`](hardening-producao.md) §5).
4. **Congelar escrita no servidor antigo** para não haver split-brain:
   ```bash
   cd /opt/major-studio
   docker compose --env-file .env -f infra/compose/docker-compose.prod.yml stop api web worker scheduler
   # opcional: parar também scheduler/worker já cobertos acima
   ```
   Faça um **último backup** se algo mudou depois do passo 2 e anote o ID do
   snapshot final.
5. No novo servidor, subir a stack (cria volumes, banco vazio e roda
   migrations) com `sudo -u major bash /opt/major-studio/infra/scripts/deploy.sh` ou
   Portainer.
6. Restaurar base + storage do snapshot externo (o script usa `RESTORE_TAG`
   porque o hostname do servidor novo é diferente):
   ```bash
   sudo RESTORE_TAG=HOSTNAME_ANTIGO /opt/major-studio/infra/scripts/restore.sh <SNAPSHOT_ID> --yes
   ```
   - `restore.sh` para `api/web/worker/scheduler`, recria o banco, restaura o
     dump, reaplica ACLs/revokes e sincroniza o `storage-snapshot` de volta para
     o SeaweedFS/bucket.
   - Se o snapshot for mais antigo que a release atual, rode as migrations no
     serviço one-off (única service com URL owner/DDL; a head inclui a `0057`
     com as funções `SECURITY DEFINER` e `major_system NOLOGIN BYPASSRLS`):
     ```bash
     cd /opt/major-studio
     docker compose --env-file .env -f infra/compose/docker-compose.prod.yml \
       --profile migrations run --rm --no-deps migrate
     docker compose --env-file .env -f infra/compose/docker-compose.prod.yml up -d api web worker scheduler
     ```
7. **Trocar o DNS** (A/AAAA de `<dominio>`, `app.<dominio>`,
   `api.<dominio>`, `storage.<dominio>` e `*.<dominio>` se usar wildcard)
   para o IP reservado do novo servidor.
   Aguarde o TTL propagar e acompanhe o certificado:
   ```bash
   docker compose --env-file .env -f infra/compose/docker-compose.prod.yml logs -f traefik | grep -i acme
   curl -I https://app.SEU_DOMINIO
   curl -fsS https://api.SEU_DOMINIO/health
   ```
8. **Validar antes de desligar o antigo**:
   - login no painel, listar clientes/agenda;
   - abrir um prontuário com anexo (valida storage/presigned URL);
   - conferir fila/worker/scheduler e logs;
   - testar um webhook/ mensagem WhatsApp se aplicável;
   - testar o console master `/sistema` com step-up: gerar token no servidor
     com `sudo -u major ./infra/scripts/system-step-up.sh <action> <tenant_uuid>`
     e colar no painel (padrão 60s, uso único, vinculado à ação/tenant;
     `SYSTEM_STEP_UP_SECRET` presente no `.env`);
   - rodar `sudo -i /opt/major-studio/infra/scripts/test-restore.sh` no novo servidor
     (com `RESTORE_TAG` do host novo após o primeiro backup novo).
9. Manter o servidor antigo **parado com volumes intactos** por alguns dias
   como rollback. Se falhar, reverta o DNS para o IP antigo e religue os
   serviços. Só depois descarte o antigo.

### Rollback rápido

- **DNS:** voltar registros A/AAAA para o IP antigo (TTL baixo já preparado).
- **Servidor antigo:** `docker compose --env-file .env -f infra/compose/docker-compose.prod.yml up -d`
  (não subir os dois servidores escrevendo no mesmo banco ao mesmo tempo).
- **Storage/DB:** nunca apague volumes antigos nem snapshots do restic antes
  da validação completa.

---

## 4. Mudança de domínio (mesmo servidor ou após migrar)

1. Aponte o DNS novo (`<novo>`, `app.<novo>`, `api.<novo>`,
   `storage.<novo>` e wildcard se usar) para o IP do servidor.
2. Atualize `.env` com `change-domain.sh` (no Portainer use `--no-restart` e
   atualize as variáveis da Stack):
   ```bash
   sudo ./infra/scripts/change-domain.sh novo-dominio.com \
     --email admin@novo-dominio.com \
     --email-from noreply@novo-dominio.com
   ```
   O script atualiza `DOMAIN_BASE`, `ACME_EMAIL`, `EMAIL_FROM`, recria
   Traefik/API/Web e restaura o `.env` em falha. `PUBLIC_BOOKING_BASE_URL`,
   `WEB_BASE_URL`, `STORAGE_PUBLIC_ENDPOINT` (`https://storage.<domínio>`) e
   `NEXT_PUBLIC_*` do compose são derivados de `DOMAIN_BASE`.
3. Atualize integrações externas:
   - Meta: Callback URL do webhook (`https://api.<novo>/api/v1/whatsapp/webhook`),
     Allowed domains, Valid OAuth redirect URIs e campo Site (se o app estiver
     em revisão);
   - Provedor de e-mail/ SPF/DKIM e `EMAIL_FROM`;
   - Agendadores/Pix ou outros webhooks que apontem para o domínio antigo;
   - App mobile/deep links, se existirem.
4. Valide HTTPS/health/login/anexo/webhook Meta; mantenha o domínio antigo
   redirecionando/ativo durante a transição se possível.

---

## 5. Erros comuns que quebram a migração

- **Regenerar `.env` no servidor novo** (bootstrap em diretório vazio) e perder
  o `ENCRYPTION_KEY` antigo → dados criptografados ilegíveis e sessões/segredos
  inválidos.
- **Não guardar `RESTIC_PASSWORD`/credenciais do bucket fora do servidor** →
  backup criptografado inútil em perda total.
- **Não congelar o servidor antigo** antes do snapshot final → dados novos no
  antigo são perdidos ou há escrita dupla.
- **Trocar DNS sem liberar 80/443 no novo servidor** (VCN/iptables Oracle) →
  Let's Encrypt não emite e webhook Meta falha.
- **Mudar domínio na Meta só no `.env`** → webhook deixa de chegar; atualize o
  painel da Meta.
- **Rodar `restore.sh latest` em servidor novo sem `RESTORE_TAG`** → a tag do
  restic é o hostname antigo; use o ID do snapshot ou `RESTORE_TAG=host-antigo`.
- **Apagar volumes/imagens/restic antigos cedo demais** → sem rollback.
- **Esquecer o backup offsite após migrar:** confirme que os crons novos
  rodaram (`systemctl status cron`, `/var/log/major-backup.log`,
  `/var/log/major-test-restore.log`) e rode um `backup.sh` manual.

## 6. Checklist rápido de migração

- [ ] Backup offsite + `test-restore.sh` verdes antes de começar.
- [ ] TTL do DNS reduzido; IP reservado definido.
- [ ] Servidor antigo congelado; snapshot final anotado.
- [ ] Novo servidor com bootstrap, `.env` antigo (com `SYSTEM_STEP_UP_SECRET` e sem `SYSTEM_DATABASE_URL`/`POSTGRES_SYSTEM_PASSWORD`) e `/root/.restic-env` copiados.
- [ ] Stack nova saudável; restore do DB + storage concluído; migrations na head (inclui `0057` — `major_system NOLOGIN BYPASSRLS` + funções `SECURITY DEFINER`).
- [ ] Step-up do console master validado via `infra/scripts/system-step-up.sh` (60s, uso único).
- [ ] DNS alternado; certificado novo emitido; HTTPS/health/login/anexo OK.
- [ ] Webhook Meta/ SMTP/ links públicos validados (atualizar Meta se domínio mudou).
- [ ] Servidor antigo mantido como rollback por alguns dias; depois descartado com segurança.
