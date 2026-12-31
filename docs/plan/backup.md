# Backup e Restore — Major Studio

> Estratégia de backup **100% dos dados** (base PostgreSQL + storage
> S3/SeaweedFS + configurações/segredos), com cópia offsite criptografada,
> retenção, teste mensal de restore e runbook de migração de servidor.
> Inspirado no modelo `amberfy-infra` (restic + healthchecks).

---

## 1. Objetivos e garantias

| Requisito | Como é atendido |
| :--- | :--- |
| Base completa (todos os tenants, via RLS) | `pg_dump -Fc` como `POSTGRES_USER` (superuser) captura 100% das tabelas, ignorando RLS |
| Prontuários/anexos (storage) | `rclone sync` do bucket S3/SeaweedFS para um snapshot local que entra no restic |
| Configurações e segredos | `.env` + `infra/` completa (compose, Traefik, SeaweedFS, scripts, init SQL e Makefile) entram no snapshot restic |
| Cópia offsite criptografada | restic → S3-compatible (R2/Linode/B2/AWS/Oracle Object Storage/MinIO), criptografia AES-256 |
| Retenção | `--keep-daily 7 --keep-weekly 4 --keep-monthly 6` (+ retenção local de dumps 7d) |
| Integridade | `pg_restore --list` valida o dump; `restic check` e `--read-data-subset=5%` aos domingos |
| Restore validado | `test-restore.sh` restaura o dump em PostgreSQL efêmero, confere contagens e verifica a presença de `.env`, `infra/` e `storage-snapshot` no snapshot |
| Dados voláteis fora do backup | Redis (sessões JWT, locks, fila/dedupe, cache) não é backup de negócio; banco + storage são a fonte da verdade |

**RPO:** 24h (dump diário às 03:15). **RTO:** minutos a horas (depende do tamanho
do dump/storage e do cenário — ver §6).

> ⚠️ **A base usa criptografia de coluna** (`ENCRYPTION_KEY` no `.env`). Um dump
> sem o `.env` é **inutilizável** — por isso o `.env` é incluído (criptografado)
> no snapshot restic. Nunca faça backup só do dump e esqueça os segredos.
>
> ⚠️ **Guarde `RESTIC_PASSWORD` e as chaves do bucket offsite em um cofre de
> senhas fora do servidor.** Se o servidor for perdido e a senha do restic
> estiver só nele, o backup criptografado é irrecuperável.

---

## 2. Arquivos

| Arquivo | Papel |
| :--- | :--- |
| `infra/scripts/backup.sh` | Orquestra: `--full` (padrão: dump + storage/anexos + restic + retenção + check + alerta) ou `--db-only` (só a base, sem anexos, em tag `<host>-db-only`) |
| `infra/scripts/backup-postgres.sh` | Primitive de dump **só da base** (mantido para uso manual) |
| `infra/scripts/backup-package.sh` | Gera pacote `.tar` integral portátil (`--full`, padrão: base + `storage-snapshot` de anexos + manifest) ou `--db-only` (só base) + sidecar `.tar.sha256` (modo 600) no servidor |
| `infra/scripts/backup-to-local.sh` | Baixa o pacote para a máquina local via SSH com SHA-256 e grava sidecar local `.tar.sha256` (`--full` padrão ou `--db-only`) |
| `infra/scripts/restore-package.sh` | Valida SHA-256/membros do `.tar` e restaura no servidor (pacote integral restaura anexos; `--neutralize` exige pacote `--db-only`) |
| `infra/scripts/restore-from-local.sh` | Confere SHA-256 local, envia o pacote (staging 700/arquivo 600) e restaura no nó via SSH |
| `infra/scripts/sanitize-db.py` | Anonimiza/apaga PII para homologação (nome, contato, notas, chat, auditoria, `fiscal_invoices.payload` e textos livres) com verificação em transação |
| `infra/scripts/restore.sh` | Restore guiado **in-place** a partir do restic (snapshot integral restaura base + anexos; `--allow-db-only` para snapshot só de base) |
| `infra/scripts/test-restore.sh` | Teste mensal: restaura o dump num PG efêmero e valida |
| `infra/scripts/restic-env.example` | Template de `/root/.restic-env` (NUNCA comitar com valores reais) |
| `infra/scripts/common.sh` | Helpers compartilhados (`compose`, `env_get`, `rclone_src_env`, `log`, `die`) |

---

## 3. Segredos e privilégios

### `/root/.restic-env` (chmod 600, fora do alcance do usuário de deploy)

```bash
export RESTIC_REPOSITORY="s3:https://<endpoint>/<bucket>/major-backups"
export RESTIC_PASSWORD="..."          # exclusiva deste repositório
export AWS_ACCESS_KEY_ID="..."        # gravação no bucket de backup
export AWS_SECRET_ACCESS_KEY="..."
```

- O `RESTIC_PASSWORD` **não** é o mesmo do `.env` do app; é só do repositório de backup.
- Rodar como root (`sudo -i`) é obrigatório: o script lê `/root/.restic-env` e
  precisa do Docker. Mantém o segredo longe do usuário de deploy (mesma tese do amberfy).

### `.env` (app)

Ganhou `BACKUP_HEALTHCHECK_URL` (healthchecks.io, opcional) e mantém
`BACKUP_WEBHOOK_ALERT_URL` (Slack/Discord/HTTP) para alerta de falha.
Também guarda o segredo `SYSTEM_STEP_UP_SECRET` do step-up token do console
master (`/sistema`), obrigatório e injetado apenas no serviço `api` — o `.env`
completo entra criptografado no snapshot restic (`chmod 600`, nunca no git).

---

## 4. Instalação

O `bootstrap-server.sh` já:

1. Instala `restic` e `rclone`.
2. Instala o cron diário **03:15** (`backup.sh`) e o cron **mensal de teste de
   restore** (1º domingo do mês, `test-restore.sh`) em `/etc/cron.d/major-backup`.
3. Copia `restic-env.example` → `/root/.restic-env` (chmod 600) para você preencher.

Passos manuais pós-bootstrap (obrigatórios antes dos primeiros clientes):

```bash
# 1. Crie o bucket S3-compatible externo (R2/B2/AWS/Oracle Object Storage...)
# 2. Preencha o repositório, senha e credenciais
sudo nano /root/.restic-env
# 3. Guarde RESTIC_PASSWORD/credenciais em cofre fora do servidor!

# 4. Inicialize o repositório (uma única vez)
source /root/.restic-env
restic init

# 5. Valide o backup interno + externo completo (base, storage, .env, infra)
sudo -i /opt/major-studio/infra/scripts/backup.sh

# 6. Valide o restore (DB efêmero + presença de .env/infra/storage no snapshot)
sudo -i /opt/major-studio/infra/scripts/test-restore.sh

# 7. (opcional) configure healthchecks.io e alerta de falha
#    BACKUP_HEALTHCHECK_URL=https://hc-ping.com/<uuid> no /opt/major-studio/.env
#    BACKUP_WEBHOOK_ALERT_URL=https://... no /opt/major-studio/.env
```

> **Backup que nunca foi restaurado não é backup.** O cron mensal já é instalado
> pelo bootstrap; além dele, valide manualmente login + download de um anexo
> após o primeiro restore. Para testar um snapshot de outro servidor use
> `sudo RESTORE_TAG=host-antigo /opt/major-studio/infra/scripts/test-restore.sh`.

---

## 5. Operação

### Backup manual

O `backup.sh` tem dois modos explícitos:

```bash
# Integral (padrão): base + anexos dos prontuários + .env + infra
sudo -i /opt/major-studio/infra/scripts/backup.sh
sudo -i /opt/major-studio/infra/scripts/backup.sh --full

# Só a base (NÃO inclui anexos/storage)
sudo -i /opt/major-studio/infra/scripts/backup.sh --db-only
```

> O **dump do PostgreSQL sozinho não contém anexos**. Os anexos dos prontuários
> ficam no storage S3/SeaweedFS e só entram no backup `--full` (via
> `rclone sync` para `storage-snapshot/`) ou no pacote `.tar` `--full` do
> `backup-package.sh`. O modo `--db-only` gera um snapshot separado com tag
> `<host>-db-only` e não substitui a retenção dos snapshots integrais.

No modo `--full`, o que faz em ordem:

1. `backup-postgres.sh` → `backups/postgres/major-<ts>.dump` (validado, retenção local 7d).
2. `rclone sync` do bucket de storage (SeaweedFS/S3) → `backups/storage-snapshot/` (incremental; falha se o storage não estiver configurado, salvo `SKIP_STORAGE_BACKUP=1` em dev).
3. `restic backup` do dump + storage + `.env` + `infra/` completo + `Makefile` (criptografado/deduplicado no bucket externo; exclui `__pycache__`/`acme.json`).
4. `restic forget` (retenção 7 diários / 4 semanais / 6 mensais) e, aos domingos, `restic check` + amostragem de 5% dos dados.
5. Confirma que o snapshot desta execução está no repositório offsite; ping de sucesso no healthchecks; falha gera webhook + ping `fail`.

### Backup sob demanda (para a sua máquina)

Roda no **seu computador**, não no servidor:

```bash
./infra/scripts/backup-to-local.sh prod-1                # --full: base + anexos
./infra/scripts/backup-to-local.sh prod-1 --full         # base + anexos (explícito)
./infra/scripts/backup-to-local.sh prod-1 --db-only      # só a base (sem anexos)
./infra/scripts/backup-to-local.sh prod-1 --no-verify    # pula a conferência
```

- Gera o pacote no nó via `backup-package.sh` (`.tar` integral com
  `major-<ts>.dump`, `storage-snapshot/` e `MANIFEST.txt`), com `umask 077`,
  tar criado já em `0600` e sidecar `major-<ts>.tar.sha256` (`chmod 600`).
- O `.tar` é o equivalente ao zip integral: `--full` exige storage configurado
  e inclui os anexos; se `STORAGE_PROVIDER`/`STORAGE_BUCKET` não estiverem
  configurados, falha em vez de gerar pacote incompleto. Use `--db-only` só
  quando quiser deliberadamente um pacote sem anexos.
- `MANIFEST.txt` registra `backup_type=full|db_only` e `storage_included=0|1`.
- Baixa por `rsync --partial --inplace` (retoma após queda) e confere tamanho +
  SHA-256 contra o que o nó reportou; grava sidecar local `.sha256` (`0600`).
- `restore-from-local.sh` exige esse sidecar (ou `--sha256=<hex>`), confere o
  hash antes de enviar, usa staging remoto `~/.major-restore` com modo `700` e
  arquivo `600`, e repassa `--sha256` ao `restore-package.sh`.
- O `restore-package.sh` valida o SHA-256 do `.tar` **antes de extrair**,
  rejeita membros não regulares (symlinks/hardlinks), caminhos absolutos/`..`
  e qualquer entrada fora de `MANIFEST.txt`, `major-*.dump` e
  `storage-snapshot/`, e confere tamanho/SHA-256 do dump declarado no
  `MANIFEST.txt` antes de qualquer operação destrutiva.
- O pacote **não** inclui o `.env` (segredos) — para DR completo use o restic.
- `backup-package.sh` roda como usuário de deploy (sem root); o storage usa as
  credenciais `STORAGE_*` do `.env` do próprio servidor.

### Restaurar em outra instância (homologação)

Fluxo típico para popular homolog com dados de produção **anonimizados**:

```bash
./infra/scripts/backup-to-local.sh prod-1 --db-only          # baixa só a base
./infra/scripts/restore-from-local.sh homolog --neutralize   # restaura + anonimiza
```

- `restore-from-local.sh` envia o `.tar` por `rsync` e dispara o
  `restore-package.sh` no nó de destino.
- `--neutralize` **exige pacote `--db-only`**: o `restore-package.sh` (e o
  `restore-from-local.sh`) rejeitam fail-closed qualquer pacote que contenha
  `storage-snapshot`, para não copiar anexos clínicos brutos de produção para
  o bucket de homologação.
- `--neutralize` roda o `sanitize-db.py` após o restore, anonimizando/apagando:
  nomes, telefones, e-mails, endereços, notas clínicas, conversas da IA,
  auditoria, conexões WhatsApp, `fiscal_invoices.payload` (redigido) e textos
  livres (`cash_register_sessions`, `automation_runs`, `tenant_payments`,
  `tithe_deliveries`, `client_credit_usages`, `stock_movements`,
  `tenant_billing`). Todos os usuários passam a logar com a senha
  `Major@Homolog123`.
- O `sanitize-db.py` conecta como owner (`MIGRATION_DATABASE_URL`) no serviço
  one-off `migrate` (sem fallback para `DATABASE_URL`/`major_app`), verifica
  que o role ignora RLS (`rolsuper`/`rolbypassrls`), confere linhas afetadas
  por operação, valida que não restam colunas PII preenchidas nem nomes
  originais de clientes em textos livres, roda em transação e exige `--yes`.
  Qualquer divergência reverte tudo e retorna erro.

### Restore in-place (mesmo servidor, voltar no tempo)

```bash
sudo -i /opt/major-studio/infra/scripts/restore.sh            # último snapshot
sudo -i /opt/major-studio/infra/scripts/restore.sh <snapshot> # snapshot específico
```

O script lista os snapshots, pede confirmação (`RESTAURAR`), faz **dump de
segurança** do estado atual, para os serviços de aplicação, recria a base,
restaura o storage e sobe tudo de volta.

- Snapshot integral restaura base + anexos; se o snapshot tiver
  `storage-snapshot` e o storage não estiver configurado, o script **falha
  antes de dropar a base**.
- Snapshot gerado com `--db-only` (sem `storage-snapshot`) só é restaurado com
  `--allow-db-only --yes`, e os anexos atuais do bucket são preservados.

Após o `pg_restore`, `restore.sh`, `restore-package.sh` e `restore-postgres.sh`
reaplicam explicitamente os grants/revokes (role `major_app` `NOBYPASSRLS`,
`major_system` `NOLOGIN BYPASSRLS` sem senha, `REVOKE UPDATE, DELETE ON
audit_logs` e `REVOKE ALL ... FROM PUBLIC` nas funções `SECURITY DEFINER` da
migration `0057`) antes de religar a aplicação. O
`restore-postgres.sh` exige checksum SHA-256 do dump (sidecar `.dump.sha256`
gerado pelo `backup-postgres.sh`, `MANIFEST.txt` correspondente ou
`--sha256=<hex>`).

### Teste de restore (sem tocar em produção)

```bash
sudo -i /opt/major-studio/infra/scripts/test-restore.sh
```

Baixa o último dump do restic, restaura num PostgreSQL efêmero e valida
contagens de `tenants`, `users` e `clients`.

---

## 6. Disaster recovery (servidor inteiro perdido)

O procedimento completo, incluindo troca de servidor, congelamento de escrita,
restore do snapshot, DNS e rollback, está em
[`migracao-servidor.md`](migracao-servidor.md). Resumo:

1. Provisionar servidor novo (`oracle-always-free.md` / `bootstrap-server.sh`).
2. Copiar `/root/.restic-env` do cofre para o novo servidor (`chmod 600`) e
   **restaurar o `.env` antigo** em `/opt/major-studio/.env` antes do primeiro deploy
   (mesmo `ENCRYPTION_KEY`/segredos). Atualize o `.env` antigo com as variáveis
   novas de hardening (`SYSTEM_STEP_UP_SECRET` forte — 64 chars alfanuméricos,
   obrigatório e só na API; `POSTGRES_APP_PASSWORD` distinto do owner;
   `POSTGRES_SYSTEM_USER=major_system` sem senha; `PAYMENT_PROVIDER` real) e
   remova as variáveis obsoletas `POSTGRES_SYSTEM_PASSWORD` e
   `SYSTEM_DATABASE_URL` (não existe mais login `major_system`). Em ambiente
   existente rode o init script idempotente e aplique as migrations incluindo a
   `0057` (funções `SECURITY DEFINER` + `major_system NOLOGIN BYPASSRLS`; ver
   [`hardening-producao.md`](hardening-producao.md) §5).
3. Subir a stack (`deploy.sh`/Portainer) e restaurar base + storage do snapshot:
   ```bash
   sudo RESTORE_TAG=HOSTNAME_ANTIGO /opt/major-studio/infra/scripts/restore.sh <SNAPSHOT_ID> --yes
   ```
   (ou `restore.sh latest` se o hostname for o mesmo). Rodar migrations se o
   snapshot for mais antigo que a release:
   `docker compose --env-file .env -f infra/compose/docker-compose.prod.yml --profile migrations run --rm --no-deps migrate`.
4. Trocar DNS (`dominio`, `app`, `api`, opcional wildcard) para o novo IP
   reservado; aguardar TTL e emissão do certificado no Traefik.
5. Validar login, agenda, um prontuário **com anexo** (storage), fila/worker e
   webhook WhatsApp. Se o domínio mudou, atualizar Callback URL/Allowed domains
   na Meta e `EMAIL_FROM`/SMTP; usar `change-domain.sh` para alterar `.env`.
6. Rodar `test-restore.sh` no novo servidor; manter o antigo parado como
   rollback por alguns dias antes de descartar.

> **O compose sozinho não migra dados.** Volumes nomeados (`major_pgdata`,
> `major_seaweedfsdata`), `.env` e credenciais do restic são obrigatórios;
> certificados podem ser reemitidos no servidor novo.

---

## 7. Riscos e evolução futura

- **RPO 24h**: um `pg_dump` noturno perde até 1 dia. Para PITR (point-in-time),
  é preciso WAL archiving + `pg_basebackup` (postgres `wal_level=replica`,
  `archive_command` apontando para o restic/S3). Fica como evolução.
- **Consistência do storage vs. base**: a base e o bucket são copiados em
  momentos diferentes (janela de segundos). Anexo criado entre o dump e o
  `rclone sync` pode ficar órfão no snapshot do storage (janela pequena, aceita).
- **Storage `s3`/SeaweedFS**: `backup.sh --full` e `backup-package.sh --full`
  falham explicitamente se o storage não estiver configurado
  (`STORAGE_PROVIDER=s3` e `STORAGE_BUCKET`); use `--db-only` para backup só da
  base. Em dev, `SKIP_STORAGE_BACKUP=1` continua permitido no `backup.sh`. O
  pacote portátil não inclui `.env` (use restic para DR completo com segredos).
- **Restore fail-closed**: `restore.sh` e `restore-package.sh` validam a
  configuração do storage antes de operação destrutiva; pacote/snapshot com
  anexos não é restaurado sem storage configurado. Restore de snapshot
  `--db-only` no `restore.sh` exige `--allow-db-only`.
- `restore.sh`/`restore-package.sh` exigem e validam o `MANIFEST.txt`
  (dump declarado no diretório do manifesto, sem symlink/path traversal,
  tamanho e SHA-256 exatos) e o SHA-256 do próprio pacote `.tar` antes de
  extrair/executar `pg_restore`; membros inseguros ou entradas inesperadas são
  rejeitados e um `*.dump` vindo de anexo de clínica nunca é selecionado.
- **Neutralização e storage:** `sanitize-db.py` não sanitiza arquivos do
  storage; por isso `--neutralize` só aceita pacote `--db-only`. O bucket do
  ambiente de homologação deve ser separado e vazio antes do restore.
- **Backup de anexos:** o `test-restore.sh` valida a presença do snapshot de
  storage, conta os arquivos em `storage-snapshot` e falha se a base tiver
  anexos (`medical_record_attachments`) sem arquivos no snapshot; faça também
  um teste manual de abrir um anexo após restore.
- **Versões de `restic`/`rclone`**: o bootstrap instala `restic` via release
  oficial fixada; `rclone` vem do apt. Registre/atualize conforme necessário.
