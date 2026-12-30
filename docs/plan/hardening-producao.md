# Hardening de Produção — Major Studio

Checklist **verificável** de endurecimento da infraestrutura, supply chain e
borda. A auditoria que originou este documento foi **estática** (revisão de
código/configuração e lockfiles): os itens de firewall/cloud, pentest e testes
dinâmicos abaixo **precisam ser executados e evidenciados antes de expor
clientes reais em produção**.

---

## 1. Firewall e Security Groups (rede/cloud)

Objetivo: somente **80/443** públicos; SSH restrito; nenhum banco, cache,
storage S3 ou Portainer acessível da internet.

- [ ] UFW ativo na instância (`sudo ufw status numbered`) com política padrão
      `deny incoming` e apenas:
  - `22/tcp` (ou porta SSH customizada) **restrita aos IPs/faixas do
    administrador** (`ufw allow from <CIDR> to any port 22 proto tcp`); nunca
    `0.0.0.0/0` para SSH em produção;
  - `80/tcp` e `443/tcp` públicos.
- [ ] Security List/NSG da VCN (Oracle Cloud) ou Security Group equivalente
      espelha exatamente o UFW: Ingress 22 restrito + 80/443; nenhuma outra
      porta de Ingress liberada.
- [ ] SSH somente por chave (`PasswordAuthentication no`,
      `PermitRootLogin no` ou `prohibit-password`) e `fail2ban` ativo.
- [ ] Portas **5432/5433** (PostgreSQL), **6379/6380** (Redis), **8333/9000**
      (SeaweedFS/S3), **9000/8000/9443** (Portainer/admin) não aparecem em
      `sudo ss -lntp` em endereço público. PostgreSQL e Redis ficam apenas na
      rede Docker `major_internal` (sem `ports:` no compose de produção).
- [ ] SeaweedFS publicado **apenas em loopback** para o backup do host:
      `127.0.0.1:8333:8333` (verificar `docker compose config` e
      `ss -lntp | grep 8333`); console/filer/admin não expostos.
- [ ] Evidência externa: de uma máquina fora da VCN, executar varredura
      completa (`nmap -Pn -p- <IP>`) e confirmar que somente 22/80/443
      respondem (22 restrito por origem), sem serviços internos.
- [ ] Oracle Cloud: lembrar que regras `iptables`/`netfilter-persistent` da
      imagem podem divergir do UFW; validar `sudo iptables -S INPUT` e o
      Security List da VCN.

Comandos de verificação (registrar saída em evidência de deploy):

```bash
sudo ufw status numbered
sudo ss -lntp
sudo docker compose --env-file /opt/major-studio/.env \
  -f /opt/major-studio/infra/compose/docker-compose.prod.yml ps
nmap -Pn -p- <IP_PUBLICO>          # executar de fora da VCN
```

---

## 2. Portainer (loopback + túnel SSH)

- [ ] Portainer **nunca** publicado em `0.0.0.0:9000/9443`; subir somente em
      loopback: `-p 127.0.0.1:9443:9443` (e opcionalmente `127.0.0.1:8000`).
- [ ] Acesso apenas via túnel SSH:
      `ssh -L 9443:127.0.0.1:9443 major@servidor` e abrir
      `https://localhost:9443`.
- [ ] Autenticação forte no Portainer (senha longa/2FA se disponível),
      usuário administrador nominal, registry GHCR autenticado com PAT
      `read:packages`; nenhuma credencial em labels/env de stack.
- [ ] Evidência: `nmap -Pn -p 9000,9443,8000 <IP_PUBLICO>` deve retornar
      `filtered/closed`; `curl` externo não deve conectar.

---

## 3. GitHub — branches, tags e supply chain

- [ ] Branch `main` protegida: PR obrigatório, pelo menos 1 review aprovado,
      status checks do workflow `Pipeline` obrigatórios, push direto e force
      push bloqueados, histórico linear (ou merge commits controlados).
- [ ] Branch `develop` protegida com PR obrigatório e checks obrigatórios.
- [ ] **Tag protection** para `v*.*.*` (e para tags `develop`/`main` se
      usadas): somente mantenedores/release role podem criar/apagar tags; tags
      de release devem apontar para commit já integrado à `main` (o pipeline
      também valida via compare API e publica `unpublished-<sha>` caso
      contrário).
- [ ] Actions permissions padrão do repositório: **read-only**; workflow usa
      `permissions: contents: read` no topo e `packages: write` somente nos
      jobs de build (`build-api`/`build-web`), com `persist-credentials:
      false` em todos os checkouts.
- [ ] Todas as Actions de terceiros fixadas por **commit SHA completo** (40
      hex) com comentário da versão; atualizações via Dependabot/revisão.
- [ ] Toolchain fixo: `uv==0.13.13` instalado por wheel com SHA-256 conferido
      no CI; `pnpm` fixado em versões exatas (`9.15.9` web e `12.28.0` mobile)
      no `pnpm/action-setup`; imagens de serviço do CI PostgreSQL/Redis por
      digest; instalação sempre `--frozen`/`--frozen-lockfile` sem fallback
      que regenere lockfile.
- [ ] Environments `development`/`production` com regras de proteção e secrets
      escopados (`DEV_DEPLOY_*` só no ambiente de desenvolvimento; deploy de
      produção manual via Portainer com `IMAGE_TAG` imutável).
- [ ] Dependabot alerts + security updates habilitados para GitHub Actions,
      npm (web/mobile) e pip/uv (API).

---

## 4. TLS, headers e limite de borda (Traefik)

- [ ] TLS Let's Encrypt ativo nos hosts `app`, `api`, `storage` (e wildcard
      `*.dominio` se usar subdomínio por clínica); HTTP 80 redireciona para
      HTTPS 443; `minVersion: VersionTLS12` no `traefik.yml`.
- [ ] Headers de segurança aplicados a todos os routers (HSTS com preload,
      `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, Referrer
      Policy, Permissions Policy, remoção de `Server`/`X-Powered-By`).
- [ ] Rate limits distintos para API/web/link público
      (`api-rate-limit@file`, `web-rate-limit@file`).
- [ ] Limite de corpo no edge (`api-body-limit@file` = 1 MiB para API;
      `api-upload-body-limit@file` = 12 MiB apenas para
      `/api/v1/storage/upload/*` e `/api/v1/ai/command/transcribe`), em
      alinhamento com o middleware de body limit da API. Validar com
      `curl` que corpo acima do limite retorna `413` antes de chegar ao
      handler.
- [ ] Renovação de certificados monitorada (alerta se expirar < 14 dias) e
      `acme.json` apenas em volume nomeado, nunca no git.
- [ ] Evidência: `curl -sI https://app.<dominio>` / `api` / `storage` e scan
      TLS (`testssl.sh`/`sslyze`) sem TLS < 1.2, sem certificado expirado e
      com HSTS presente.

---

## 5. Banco, segredos e privilégios

- [ ] `.env` em `/opt/major-studio/.env` com `chmod 600`, dono do usuário de
      deploy; nunca versionado; cofre externo para `ENCRYPTION_KEY`,
      `RESTIC_PASSWORD` e credenciais do bucket offsite.
- [ ] Roles PostgreSQL separadas:
  - `POSTGRES_USER`/`major`: owner/superuser, usado **somente** no container
    PostgreSQL e no serviço one-off `migrate` (`MIGRATION_DATABASE_URL`);
  - `major_app`: `NOSUPERUSER NOBYPASSRLS`, runtime da API (`DATABASE_URL`);
  - `major_system`: `NOSUPERUSER`, sem DDL, `BYPASSRLS` apenas para console
    master (`/sistema`) e workers enumerarem tenants; senha própria
    (`SYSTEM_DATABASE_URL`), nunca igual às demais. A migration `0056`
    restringe os grants dessa role às tabelas `tenants`, `tenant_billing`,
    `tenant_payments` e `audit_logs` (sem DML amplo); o runtime não recebe
    `MIGRATION_DATABASE_URL`/owner/DDL;
  - `POSTGRES_APP_PASSWORD` e `POSTGRES_SYSTEM_PASSWORD` são obrigatórios no
    compose e o init script aborta se ausentes/iguais ao owner.
- [ ] Worker/scheduler/API **não** recebem `POSTGRES_USER`, `POSTGRES_PASSWORD`
      nem a URL owner de migrations.
- [ ] `PAYMENT_PROVIDER` obrigatório e diferente de `mock`/vazio em
      `APP_ENV=production`; bootstrap não grava `mock`.
- [ ] Migrations sempre no serviço one-off:
      `docker compose --env-file .env -f infra/compose/docker-compose.prod.yml --profile migrations run --rm --no-deps migrate`.
- [ ] Em ambiente já existente (volume `major_pgdata` criado antes do role
      `major_system`): rodar o init script idempotente no container Postgres
      após atualizar o compose/env:
      `docker compose --env-file .env -f infra/compose/docker-compose.prod.yml exec -T postgres bash /docker-entrypoint-initdb.d/01-init-rls-roles.sh`
      (garante criação/rotação de `major_app` e `major_system`).
- [ ] Redis de produção com `maxmemory` limitado (compose usa `512mb`) e
      `maxmemory-policy noeviction`, além do teto atômico de fila por tenant;
      monitorar uso de memória e alertas de rejeição de escrita.
- [ ] Backups/restores: archive e dump verificados por SHA-256 antes de
      extrair/restaurar; `--neutralize` exige pacote `--db-only` (pacote com
      `storage-snapshot` é rejeitado); ACLs/revokes reaplicados após restore
      (`audit_logs` sem UPDATE/DELETE para runtime e funções `SECURITY
      DEFINER` sem EXECUTE para PUBLIC).

---

## 6. Testes dinâmicos e pentest obrigatórios antes de produção

Nenhum teste dinâmico/pen-test foi executado na auditoria estática. Antes de
abrir para clientes reais, executar e arquivar evidências:

- [ ] **Varredura de rede externa**: `nmap -Pn -p-` e scan de UDP comum;
      confirmar somente 22/80/443.
- [ ] **TLS**: `testssl.sh --full https://api.<dominio>` (e app/storage) sem
      TLS < 1.2, cipher suites fracas, certificado expirado ou HSTS ausente.
- [ ] **DAST autenticado e não autenticado**: ZAP/Burp contra `app`, `api` e
      rotas públicas (`/{slug}`, webhook WhatsApp), com foco em auth,
      rate-limit, body limit (413), XSS, open redirect, upload e headers.
- [ ] **Zero-Leak multi-tenant**: criar 2 tenants de teste, tentar leitura/
      escrita cruzada por IDs diretos (esperado `404`), RBAC de 3 níveis
      (COLLABORATOR/ADMIN/OWNER), JWT revogado (`401`), console master sem
      `X-System-Token` (`401/403`).
- [ ] **Body limit / DoS**: POST grande em `/api/v1/auth/login` e webhook
      (esperado `413` no Traefik/API), upload próximo ao limite permitido,
      verificar memória/CPU estáveis.
- [ ] **Restore drill**: gerar pacote com `backup-package.sh`, conferir
      `.sha256`, restaurar em homologação com `--db-only --neutralize`,
      validar que `sanitize-db.py` passa nas verificações, que `audit_logs`
      não permite UPDATE/DELETE para `major_app`, e que storage não foi
      copiado/alterado.
- [ ] **Supply chain**: `uv lock --check`, `pnpm install --frozen-lockfile`,
      auditoria de dependências (`pip-audit`/`osv-scanner`/`pnpm audit`),
      scan de imagens (Trivy/Grype) e secret scan (gitleaks).
- [ ] **Critério de aceite**: nenhum achado crítico/alto aberto sem aceite de
      risco formal do dono; achados médios com plano e prazo; revalidar após
      correções e a cada mudança relevante de infraestrutura.

---

## 7. Dependências — análise dos advisories de dev/baixa severidade

Referência: `deps/deps.json` da auditoria (63 advisories em 14 versões de
pacote). Os itens abaixo cobrem os **11 advisories de baixa severidade ou
dev** que não haviam sido analisados individualmente. Aplicados apenas
upgrades seguros dentro do range compatível (patch/minor); upgrades majors de
ferramentas de desenvolvimento ficam documentados como risco aceito
dev-only.

| Advisory | Pacote vulnerável | Severidade | Decisão / reachability | Status |
| :--- | :--- | :--- | :--- | :--- |
| `GHSA-3924-r96c-gp9w` | `minimatch@11.0.9` (web/mobile) | LOW | Ferramenta de dev/build; atualizado por override web (`11.0.10`) e `pnpm update minimatch` mobile (`11.0.30`). | Corrigido |
| `GHSA-2j99-9xr9-8qvj` | `node-forge@1.4.4` (mobile) | LOW | Só tooling Expo build; atualizado para `1.6.0` no lockfile mobile (`pnpm update node-forge`, range `^1.4.0`). | Corrigido |
| `GHSA-4f24-j528-49r3` | `node-forge@1.4.4` (mobile) | LOW | Idem — `node-forge@1.6.0` inclui o fix. | Corrigido |
| `GHSA-8vcw-c7rf-mfwq` | `node-forge@1.4.4` (mobile) | LOW | Idem. | Corrigido |
| `GHSA-c8g7-6j84-27x3` | `node-forge@1.4.4` (mobile) | LOW | Idem. | Corrigido |
| `GHSA-ch2x-r546-f75q` | `node-forge@1.4.4` (mobile) | LOW | Idem. | Corrigido |
| `GHSA-cr65-7wx4-q5vw` | `node-forge@1.4.4` (mobile) | LOW | Idem. | Corrigido |
| `GHSA-9jrq-w75r-8gcw` | `vite@5.4.21` (web, transitivo de `vitest` dev) | LOW | Vite só existe como devDependency transitiva de `vitest` (script `vitest run`); nenhum Vite dev server é configurado/exposto. Upgrade exige Vite >=6 major junto com Vitest major; risco aceito dev-only até upgrade planejado. | Risco aceito (dev-only) |
| `GHSA-82fw-gwwq-j7x9` | `vitest@2.1.9` / `@vitest/mocker@2.1.9` (web, dev) | MODERATE | Path traversal só no `mocker`/UI de dev server (`vitest --ui`/browser mode) não usado; CI roda apenas `vitest run` sem servidor exposto. Requer upgrade major Vitest 2->4 + Vite; planejado com testes de UI. | Risco aceito (dev-only) |
| `GHSA-5xrq-8626-4rwp` | `vitest@2.1.9` (web, dev) | CRITICAL | Afeta o servidor Vitest UI; não instalado/habilitado nem exposto em CI/produção (`vitest run` apenas). Mesmo upgrade major acima; não há caminho de entrada de rede. | Risco aceito (dev-only) |
| `GHSA-m959-cc7f-wv43` | `cryptography@44.0.3` (API) | LOW | Atualizado para `cryptography>=51.0.1,<52` (lock `51.0.1`); também resolve `GHSA-537c-gmf6-5ccf` (OpenSSL embutido) e demais advisories de PKCS#7/X.509 do pacote, mesmo o uso sendo apenas `Fernet`. | Corrigido |

Advisories adicionais (médios, já analisados na auditoria como no-defect):
`cross-spawn` (tooling dev), `minimatch@10.2.6` (`@expo/fingerprint` dev,
sem input não confiável; fix exige major 11), `uuid@3.4.0` (`@expo/ngrok` dev,
sem buffer provido), `parse5@7.3.0` (jsdom de testes; fix major 8),
`esbuild@0.21.5` (Vite dev server não executado), `tinypool@1.1.1` (Vitest
dev-only, excluído do runtime) e `pytest@8.4.2` (dev/test, fora da imagem de
produção via `uv sync --no-dev`). `postcss@8.4.31` foi atualizado para
`8.5.33` via override web (corrige 4 advisories).

---

## 8. Evidências esperadas do deploy

Guardar com a release (fora do repositório):

- saída de `docker compose config -q` (prod e overlay TLS);
- `docker compose ps` com todos os serviços saudáveis e `migrate` executado;
- capturas/arquivos dos scans de rede/TLS/DAST/pentest e do restore drill;
- confirmação das regras de proteção de branch/tag no GitHub (print ou API);
- confirmação de secrets/rotação e de ausência de segredos em logs/artefatos.

---

## 9. Escopo e lacunas da auditoria estática

A auditoria de segurança que originou esta rodada cobriu 62/62 unidades do
repositório com revisão independente, second check, cross-unit, lifecycle,
entry-point, dependency parsers, history e variant search. Limitações que
permanecem e devem ser consideradas no planejamento:

- **Auditoria estática:** não substitui pentest/DAST, teste de restauração
  completo com Docker Compose/rclone/restic em ambiente descartável nem
  validação das configurações reais de firewall, Security Groups, Portainer,
  TLS e proteções de branch/tag do GitHub (checklist nas seções 1–6).
- **Dependências:** `cryptography` foi atualizado para `51.0.1`, resolvendo o
  advisory de OpenSSL embutido (`GHSA-537c-gmf6-5ccf`) e os demais advisories
  do pacote. Os advisories de dev/baixa severidade foram analisados na seção
  7; os riscos dev-only de Vitest/Vite permanecem documentados até o upgrade
  major da toolchain.
- **Variant search:** a skill limita a busca a 10 prompts por repositório; os
  demais candidatos médios/baixos foram tratados diretamente na remediação,
  mas novas variantes do mesmo padrão podem existir em código futuro e devem
  passar por revisão incremental/security gates.
- **Relatório/auditoria:** o `FINAL-REPORT.md` da execução original mantém uma
  lacuna de citação de caminho de dependência (`X-addebd3656`) que não altera
  o achado principal; o relatório é um artefato histórico da auditoria.
- **Papéis de banco:** o runtime não recebe mais `MIGRATION_DATABASE_URL`
  (owner/DDL existe só no serviço one-off `migrate`). A role `major_system`
  (`NOSUPERUSER`, sem DDL, com `BYPASSRLS`) é usada pelo console master e
  workers para operações cross-tenant e teve os grants restringidos pela
  migration `0056` às tabelas `tenants`, `tenant_billing`, `tenant_payments` e
  `audit_logs`. Reduzir ainda mais o `BYPASSRLS` exigiria migrar essas
  operações para funções `SECURITY DEFINER` ou serviço separado.
- **WhatsApp multi-processo:** cada envio revalida no banco se a conta segue
  `CONNECTED` com o mesmo número/token antes da chamada HTTP; desconexão em
  outro processo invalida o envio e o token é revogado na Meta. Permanece
  apenas a janela mínima entre essa checagem e o POST HTTP em andamento.
