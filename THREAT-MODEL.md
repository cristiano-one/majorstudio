# Threat model: Major Studio
<!-- threat-model-format: 1 -->

## System
Major Studio é um SaaS multi-tenant de gestão para clínicas de estética, salões, barbearias e podologia: agendamento público via link/WhatsApp, prontuários, financeiro, MAJOR IA, console master de billing e apps web/Next.js, mobile/Expo e API FastAPI.
Roda em containers Docker atrás de Traefik v3: API, web e S3/SeaweedFS (`storage.<domínio>`) são expostos por HTTPS; PostgreSQL 16 (RLS) e Redis 7 ficam na rede interna, com workers/scheduler em containers próprios e migrations Alembic no deploy.
É operado pela equipe Major Studio (console master com senha master e sessão Redis) e por cada clínica (tenant isolado por `tenant_id` e RLS forçada).
Web/PWA e mobile consomem a mesma API REST; o Next.js reescreve `/api/v1` para a API interna. O cadastro público de tenant é controlado por `PUBLIC_SIGNUP_ENABLED`.
Testes, scripts de desenvolvimento e exemplos (`.env.example`) não sobem em produção; `infra/`, migrations e `.github/workflows/` fazem parte da operação. Itens derivados sem declaração explícita do dono estão marcados `(assumed)`.

## Principals
- P1 Paciente / visitante do link público não autenticado: controla slug da clínica, token mágico, token de agendamento/check-in/chat, nome/telefone, mensagens de chat e payloads de agendamento/Pix mock.
- P2 Usuário de clínica autenticado (COLLABORATOR, ADMIN, OWNER): controla JWT/refresh, IDs de recursos do próprio tenant, filtros, payloads CRUD, exportação LGPD, anexos e configurações permitidas ao seu papel.
- P3 Visitante de landing, cadastro, login, recuperação de senha e aceite de convite (não autenticado): controla credenciais, e-mail, slug, tokens de reset/convite e headers.
- P4 Provedor / system admin do console master: controla senha master, `X-System-Token`, `tenant_id` alvo, perfil de negócio e dados de billing/cobrança; confiável apenas para operações do console após autenticação master.
- P5 Meta / WhatsApp Cloud API (webhook assinado): controla payload JSON e header `X-Hub-Signature-256`; confiável apenas quando a assinatura HMAC com o App Secret confere, roteando mensagens pelo `phone_number_id`.
- P6 Terceiros e provedores externos (Groq/Whisper, Meta Graph, S3/SeaweedFS, SMTP, gateway): controlam respostas de API, conteúdo de armazenamento e saídas de LLM/transcrição; não confiáveis para escopo/tenant e devem ser tratados como entrada não confiável.
- P7 Operador do servidor / deploy (root, usuário de deploy, Portainer, GitHub Actions com secrets): controla variáveis de ambiente, segredos, volumes, Docker/Traefik, role owner do banco, migrations e backups; confiável para operar a infraestrutura.

## Assets
- A1 Dados de pacientes e prontuários (notas clínicas cifradas, anexos, LGPD, score, contatos): vazamento causa dano pessoal/LGPD e perda de confiança.
- A2 Dados financeiros, comissões, folha, vendas, estoque, assinaturas e agenda de cada tenant: alteração/leitura cruzada gera fraude e prejuízo operacional.
- A3 Credenciais e sessões (JWT/refresh, denylist Redis, tokens de reset/convite, sessão master, tokens Meta/WhatsApp, chaves Groq cifradas, credenciais de storage): uso indevido dá acesso persistente.
- A4 Isolamento entre tenants (RLS PostgreSQL, chaves Redis prefixadas, sessão owner restrita ao console master): quebra anula a garantia Zero-Leak.
- A5 Acesso ao console master e billing SaaS (bloqueio/desbloqueio, pagamentos, override, exportações): abuso altera acesso e receita de todos os tenants.
- A6 Integridade de agendamentos, pagamentos/Pix, comissões e bloqueio financeiro de tenant: fraude ou perda de disponibilidade/negócio.
- A7 Disponibilidade da API, webhooks, fila/workers e scheduler: indisponibilidade impede atendimento e agendamentos.
- A8 Segredos de deploy e backups (App Secret, `INTERNAL_API_TOKEN`, chaves JWT/cifra, senha do banco): exposição compromete toda a plataforma.

## Wanted
- W1 Tenant A lê ou escreve dados do tenant B (ou de outro profissional) via API autenticada, exportação LGPD, anexos, relatórios, console ou worker. Where: S1, S2, S6, S7, S8. Why: isolamento Zero-Leak é requisito central do produto.
- W2 Bypass de autenticação/RBAC ou escalonamento de papel/tenant (COLLABORATOR/ADMIN obtendo recursos OWNER, role/tenant no JWT adulterados, sessão revogada aceita). Where: S1, S3. Why: RBAC em 3 níveis e revogação imediata são obrigatórios.
- W3 Vazamento de PII/prontuários via URL pré-assinada, resposta pública, anexo ou exportação (score/is_blocked/telefone completo, TTL expirado, acesso sem JWT). Where: S1, S2, S6. Why: mascaramento e storage privado são exigidos.
- W4 Bypass do bloqueio financeiro de tenant ou acesso indevido ao console master/billing SaaS. Where: S1, S2, S7, S8. Why: bloqueio tem efeito imediato e controla receita/acesso (assumed).
- W5 Prompt injection/abuso de tools na MAJOR IA ou webhook interno que altere `tenant_id`/`user_id`/`role`, alcance outro tenant ou exfiltre dados via LLM. Where: S4, S5. Why: anti-prompt injection e `RunContext` isolado são obrigatórios.
- W6 Webhook WhatsApp/Meta forjado, replay ou com assinatura inválida que enfileire job, altere conversa/dados ou atinja outro tenant. Where: S4, S8. Why: webhook é público e dispara IA/automações (assumed).
- W7 Formula injection/XSS/SSRF em exportações CSV/XLSX, URLs, respostas públicas ou renderização web/PWA/mobile. Where: S2, S6, S7, S9. Why: dados controlados por usuário chegam a exportações e clientes (assumed).
- W8 Falha de isolamento/idempotência em worker, scheduler ou fila Redis (chave sem prefixo do tenant, lock/retry vazando contexto, replay de job). Where: S4, S8. Why: jobs processam dados de todos os tenants em segundo plano (assumed).

## Not wanted
<!-- Primeira versão: nenhum item foi declarado pelos donos como classe descartada. -->

## Validation
- V1 Achados de isolamento/RLS devem nomear a requisição, o principal, o handler até a operação, o `tenant_id` alvo e mostrar leitura/escrita cross-tenant ou ausência de contexto RLS; testes de regressão seguem o padrão de `services/api/tests/integration/test_rls.py` e `test_zero_leak_consolidated.py`.
- V2 Achados de RBAC/auth devem mostrar papel/token usado, rota e dependência ausente ou incorreta, com resposta observável (esperado 403/404 ou 401 para token revogado).
- V3 Achados de PII/mascaramento/storage devem mostrar campo/URL/token concreto e o caminho de verificação (ex.: URL com TTL > 60s, token reutilizado/expirado aceito, `score`/`is_blocked`/telefone completo em resposta pública).
- V4 Achados de MAJOR IA devem incluir o texto/áudio de entrada, o caminho do agente/tool e a prova de que `tenant_id`, `user_id`, `role` ou o escopo do `RunContext` mudou, ou de que dado de outro escopo saiu para o modelo/resposta.
- V5 Achados de webhook/fila devem mostrar o payload, assinatura/autenticação usada e o efeito observável (job enfileirado, mensagem gravada, ação executada) sem `X-Hub-Signature-256` válido ou sem `X-Internal-Token`.
- V6 Achados de console/billing devem mostrar a requisição sem `X-System-Token` válido ou o fluxo concreto em que tenant bloqueado continua acessando login/token/público/webhook/worker.
- V7 Achados de exportação/UI/infra devem mostrar o input concreto, o sink (CSV/XLSX, DOM, URL, comando/container) e o efeito; para infra, indicar arquivo de configuração e exposição de rede/segredo afetada.
- V8 Evidência de teste esperada no repositório: regressão automatizada e comandos do `AGENTS.md` (`cd services/api && ruff check . && mypy app && pytest -q --cov=app --cov-fail-under=80`; `make test-security`; lint/tsc/test/build em `apps/web` e `apps/mobile`). Revisões de unidade/diff não executam comandos; um achado cita o teste/harness que o comprova.

## Surfaces
### S1 API autenticada do tenant (CRM, agenda, prontuários, financeiro, catálogo, vendas, estoque, assinaturas, equipe, folha, comissões, automações, LGPD)
- paths: `services/api/app/api/routes/agenda.py`, `services/api/app/api/routes/clients.py`, `services/api/app/api/routes/catalog.py`, `services/api/app/api/routes/finance.py`, `services/api/app/api/routes/sales.py`, `services/api/app/api/routes/inventory.py`, `services/api/app/api/routes/payments.py`, `services/api/app/api/routes/payroll.py`, `services/api/app/api/routes/commissions.py`, `services/api/app/api/routes/subscriptions.py`, `services/api/app/api/routes/automations.py`, `services/api/app/api/routes/users.py`, `services/api/app/api/routes/tenants.py`, `services/api/app/api/schemas/**`, `services/api/app/modules/clients/**`, `services/api/app/modules/agenda/service.py`, `services/api/app/modules/finance/**`, `services/api/app/modules/sales/**`, `services/api/app/modules/inventory/**`, `services/api/app/modules/payroll/**`, `services/api/app/modules/commissions/**`, `services/api/app/modules/subscriptions/**`, `services/api/app/modules/automations/**`, `services/api/app/modules/users/**`, `services/api/app/modules/tenants/**`, `services/api/app/modules/catalog/**`, `services/api/app/modules/credits/**`, `services/api/app/modules/fiscal/**`, `services/api/app/modules/payments/**`, `services/api/app/core/auth/dependencies.py`
- reached by: P2, P3
- input: JWT/refresh, IDs e filtros por tenant, payloads JSON de CRUD, configurações da clínica, dados de exportação, credenciais de cadastro em `POST /tenants`.
- invariants:
  - I1 Rotas autenticadas derivam `Principal` do access token via `get_current_principal` e usam `get_tenant_session`, que aplica `set_tenant_context`. Enforced: `services/api/app/core/auth/dependencies.py` `get_tenant_session`.
  - I2 Recursos financeiros, folha, dízimo, relatórios, exportação e configurações de IA exigem papéis específicos com `require_roles` (ex.: exportação LGPD só OWNER). Enforced: `services/api/app/api/routes/tenants.py` `_require_owner`.
  - I3 Cadastro de tenant só é aceito com `PUBLIC_SIGNUP_ENABLED` ou `X-Internal-Token` constante-tempo. Enforced: `services/api/app/api/routes/tenants.py` `create_tenant`.
  - I4 Exportação LGPD roda no contexto RLS do tenant autenticado, decifra notas e registra auditoria com ator/IP. Enforced: `services/api/app/api/routes/tenants.py` `export_tenant_endpoint`.
  - I5 Tenant inativo ou com billing BLOCKED/CANCELED é rejeitado com 403 antes do handler. Enforced: `services/api/app/core/auth/dependencies.py` `get_current_principal`.
- sinks: queries SQL via ORM/RLS, escrita de prontuários/anexos, lançamentos financeiros, cálculo de comissões/folha, geração de exportação JSON com PII.

### S2 API pública, PWA, link de agendamento e check-in
- paths: `services/api/app/api/routes/public_booking.py`, `services/api/app/api/routes/public_pwa.py`, `services/api/app/api/schemas/public_booking.py`, `services/api/app/api/schemas/public_pwa.py`, `services/api/app/modules/agenda/public_service.py`, `services/api/app/modules/public_pwa/**`
- reached by: P1, P2 (magic-link interno), P5/P6 via links gerados
- input: slug, `token` mágico, token de check-in/agendamento/Pix/chat, nome/telefone, payloads de agendamento, mensagens de chat, datas/serviços.
- invariants:
  - I6 Toda operação pública resolve o tenant pelo slug via função `SECURITY DEFINER`, aplica `set_tenant_context` e responde 404 se o tenant estiver bloqueado. Enforced: `services/api/app/api/routes/public_booking.py` `_checkin_response`.
  - I7 Magic link só é aceito se o token existir em Redis na chave prefixada pelo tenant e não expirado. Enforced: `services/api/app/modules/agenda/public_service.py` `_validate_magic`.
  - I8 Tokens opacos de booking/chat são aleatórios (`secrets.token_urlsafe`), armazenados como hash SHA-256 e vinculados ao tenant/registro. Enforced: `services/api/app/modules/public_pwa/service.py` `_hash_opaque_token`.
  - I9 Endpoints públicos do PWA aplicam rate limit antes de criar agendamento/sessão/mensagem. Enforced: `services/api/app/modules/public_pwa/service.py` `_enforce_rate_limit`.
  - I10 Respostas públicas de agendamento não expõem `score`/`is_blocked` e o check-in retorna apenas primeiro nome, serviço, profissional e horário. Enforced: `services/api/app/api/schemas/public_booking.py` `PublicAppointmentResponse`.
- sinks: criação/cancelamento/reagendamento de consultas, geração de cobrança Pix mock, gravação de chat público, leitura de disponibilidade e dados mínimos de agendamento.

### S3 Autenticação, login, refresh, recuperação e convite
- paths: `services/api/app/api/routes/auth.py`, `services/api/app/core/auth/**`, `services/api/app/api/schemas/**`
- reached by: P2, P3
- input: slug do tenant, e-mail, senha, refresh token, token de reset/convite, headers `Authorization`.
- invariants:
  - I11 Senhas usam Argon2 e login com usuário inexistente executa verificação dummy para reduzir enumeração por tempo. Enforced: `services/api/app/core/auth/security.py` `verify_dummy_password`.
  - I12 `decode_token` valida assinatura, issuer, audience, expiração, claims obrigatórias e tipo access/refresh. Enforced: `services/api/app/core/auth/security.py` `decode_token`.
  - I13 Access tokens aceitos passam por denylist de `jti` e timestamp de revogação em massa por usuário no Redis. Enforced: `services/api/app/core/auth/dependencies.py` `get_current_principal`.
  - I14 Reset/convite usam token aleatório com expiração no Redis, apagam o token após uso e revogam todas as sessões do usuário. Enforced: `services/api/app/api/routes/auth.py` `_reset_password`.
  - I15 `forgot-password` responde mensagem genérica mesmo quando tenant/usuário não existe. Enforced: `services/api/app/api/routes/auth.py` `forgot_password`.
- sinks: emissão de JWT, criação de sessão/refresh, alteração de senha, revogação de tokens, envio de e-mail com link de recuperação.

### S4 Webhook WhatsApp/Meta e fila de entrada
- paths: `services/api/app/api/routes/whatsapp.py`, `services/api/app/modules/whatsapp/**`, `services/api/app/core/meta_signature.py`, `services/api/app/core/crypto.py`, `services/api/app/integrations/meta_whatsapp.py`
- reached by: P5, P2 (gestão da conexão), P6
- input: query string de verificação (`hub.mode`, `hub.verify_token`, `hub.challenge`), corpo bruto JSON com header `X-Hub-Signature-256`, `phone_number_id`, mensagens/telefones, código/WABA/PIN de conexão.
- invariants:
  - I16 `POST /whatsapp/webhook` só prossegue com HMAC-SHA256 do corpo bruto conferindo em tempo constante com o App Secret, falhando fechado se ausente. Enforced: `services/api/app/core/meta_signature.py` `verify_meta_signature`.
  - I17 Verificação `GET /whatsapp/webhook` compara `hub.verify_token` em tempo constante e exige `hub.mode=subscribe`. Enforced: `services/api/app/core/meta_signature.py` `verify_meta_verify_token`.
  - I18 Webhook resolve o tenant por `phone_number_id`, ignora tenant bloqueado/inativo e enfileira job mínimo com dedupe estável por `phone_number_id:external_id`. Enforced: `services/api/app/modules/whatsapp/queue.py` `build_inbound_job_id`.
  - I19 Worker valida `phone`/`text`/`external_id` do job antes de processar e encerra erro definitivo sem retry. Enforced: `services/api/app/modules/whatsapp/queue.py` `validate_inbound_payload`.
  - I20 Tokens de acesso e PIN do WhatsApp são cifrados em repouso e nunca retornados pela API. Enforced: `services/api/app/modules/whatsapp/service.py` `encrypt_text`.
- sinks: chamadas à API Meta Graph, enfileiramento de jobs Redis, gravação de mensagens de conversa, envio de mensagens WhatsApp, gravação de credenciais cifradas.

### S5 MAJOR IA, agentes, tools, privacidade e provedores LLM
- paths: `services/api/app/api/routes/ai.py`, `services/api/app/modules/ai/**`, `services/api/app/integrations/groq.py`
- reached by: P1 (via WhatsApp/link), P2 (central/atendimento), P5/P6 (webhook/LLM)
- input: mensagens de texto/áudio, histórico de conversa, persona/configuração da clínica, chave/modelo Groq, payload do webhook interno, respostas do provedor LLM.
- invariants:
  - I21 Webhook interno de IA exige `X-Internal-Token` comparado em tempo constante. Enforced: `services/api/app/core/internal_auth.py` `verify_internal_token`.
  - I22 Dependências do agente (`tenant_id`, `user_id`, `role`, sessão) são montadas pelo backend autenticado e acessadas apenas via `RunContext`, não a partir de texto do usuário/modelo. Enforced: `services/api/app/modules/ai/agent.py` `AgentDeps`.
  - I23 Texto e saída de tools passam pelo `PiiVault` (pseudonimização/restauração validada) antes de chegar ao modelo ou ao cliente. Enforced: `services/api/app/modules/ai/agent.py` `_wrap_tool_with_privacy`.
  - I24 Respostas do modelo só são restauradas com tokens conhecidos do vault; token desconhecido/inválido é rejeitado. Enforced: `services/api/app/modules/ai/privacy.py` `PiiVault.restore_and_validate`.
  - I25 Chave Groq da clínica é cifrada em repouso, decifrada só no uso pelo provedor e nunca retornada. Enforced: `services/api/app/modules/ai/providers.py` `decrypt_text`.
  - I26 Rotas da central de IA exigem `require_ai_inbox`/papel de gestão e mascaram telefone para COLLABORATOR. Enforced: `services/api/app/core/auth/dependencies.py` `require_ai_inbox`.
- sinks: chamadas a Groq/Whisper com texto/áudio, gravação de conversas/mensagens e vault no Redis, criação de rascunhos financeiros/agendamentos via tools, envio de WhatsApp.

### S6 Storage de anexos e prontuários
- paths: `services/api/app/api/routes/storage.py`, `services/api/app/core/storage.py`
- reached by: P1 (URL assinada emitida para paciente, se aplicável), P2, P6 (S3/SeaweedFS)
- input: token de upload/download, headers `Content-Type`/`Content-Length`, bytes do arquivo, chave do objeto e URL pré-assinada.
- invariants:
  - I27 Token local é HMAC sobre payload JSON com ação (`u`/`d`), chave, expiração e limite de tamanho; assinatura e expiração são verificadas em tempo constante. Enforced: `services/api/app/core/storage.py` `LocalStorage._verify`.
  - I28 Caminho local resolve dentro do diretório raiz e rejeita path traversal/chave fora da raiz. Enforced: `services/api/app/core/storage.py` `LocalStorage._path_for`.
  - I29 Upload local confere `Content-Type` declarado contra o grant, rejeita vazio e impõe tamanho máximo durante o stream. Enforced: `services/api/app/api/routes/storage.py` `upload_endpoint`.
  - I30 Presigned S3 usa TTL configurável (padrão 60s) e bucket privado; download local envia `Cache-Control: private, no-store` e `nosniff`. Enforced: `services/api/app/core/storage.py` `S3Storage.presign_download`.
  - I31 Presign de anexo exige autenticação e `content_type` da allowlist de MIME. Enforced: `services/api/app/modules/clients/service.py` `ALLOWED_MIME_TYPES`.
- sinks: leitura/escrita de arquivos privados, geração de URL pré-assinada de upload/download, exclusão de objetos, entrega de anexo clínico.

### S7 Console master, billing SaaS, dashboard e exportações
- paths: `services/api/app/api/routes/system.py`, `services/api/app/api/routes/system_billing.py`, `services/api/app/modules/billing/**`
- reached by: P4, P7
- input: senha master, `X-System-Token`, `tenant_id`, filtros/período/status, payloads de pagamento/bloqueio/desbloqueio/cancelamento/reativação, formato de exportação (`xlsx`/`csv`).
- invariants:
  - I32 Toda rota do console, exceto login, exige `X-System-Token` presente em sessão Redis válida. Enforced: `services/api/app/api/routes/system.py` `require_system_admin`.
  - I33 Login master compara senha em tempo constante, limita 10 tentativas por IP em 15 min, responde 503 sem senha configurada e emite token aleatório com TTL de 30 min. Enforced: `services/api/app/api/routes/system.py` `system_login`.
  - I34 Sessão cross-tenant owner é criada apenas por `get_system_session` para rotas do console; rotas de tenant usam a engine da aplicação sujeita à RLS. Enforced: `services/api/app/db/session.py` `get_system_session`.
  - I35 Ações de billing master registram auditoria com tenant, IP, ação e detalhes. Enforced: `services/api/app/api/routes/system.py` `_audit_billing_action`.
  - I36 Exportações CSV/XLSX do dashboard sanitizam textos contra formula injection. Enforced: `services/api/app/modules/billing/dashboard_export.py` `sanitize_formula_text`.
- sinks: listagem cross-tenant de tenants/billing, registro de pagamentos, bloqueio/desbloqueio/cancelamento/reativação, geração de CSV/XLSX, auditoria.

### S8 Workers, scheduler, fila Redis e locks
- paths: `services/api/app/workers/**`, `services/api/app/core/locks.py`, `services/api/app/core/redis.py`
- reached by: P7 (execução/agendamento), P5/P6 (jobs de webhook/automações), P2 (ações que enfileiram jobs)
- input: payloads de jobs Redis, nomes de jobs configurados, locks/chaves Redis, dados de tenants ativos, respostas de WhatsApp/e-mail.
- invariants:
  - I37 Scheduler adquire lock Redis com TTL por job e libera o lock no `finally`, tolerando falha de liberação pelo TTL. Enforced: `services/api/app/workers/scheduler.py` `_run_job`.
  - I38 Workers que percorrem tenants usam sessão owner somente para enumerar tenants ativos/não bloqueados e processam cada tenant com sessão da aplicação + `set_tenant_context`, fazendo rollback em erro. Enforced: `services/api/app/workers/automations.py` `run_all`.
  - I39 Jobs de automação só processam tenants ativos com billing ACTIVE/PAST_DUE ou sem billing. Enforced: `services/api/app/workers/automations.py` `run_all`.
  - I40 Chaves Redis de dados de tenant são prefixadas por `tenant:{id}:`. Enforced: `services/api/app/core/redis.py` `tenant_key`.
- sinks: execução de automações/envio de mensagens, criação de créditos de aniversário, atualização de bloqueio por billing, leitura/escrita Redis, chamadas à fila.

### S9 Clientes Web, PWA e Mobile
- paths: `apps/web/app/**`, `apps/web/components/**`, `apps/web/lib/**`, `apps/web/public/**`, `apps/web/next.config.ts`, `apps/mobile/src/**`, `apps/mobile/App.tsx`
- reached by: P1, P2, P3, P4, P7 (build/deploy)
- input: respostas da API, dados digitados em formulários, tokens armazenados no dispositivo/navegador, URLs públicas, QR codes, service worker cache.
- invariants:
  - I41 Clientes anexam o access token como `Authorization: Bearer` e concentram chamadas em `/api/v1`, que o Next.js faz rewrite para a API interna. Enforced: `apps/web/next.config.ts` `rewrites`.
  - I42 Mobile guarda access/refresh tokens em `expo-secure-store` e não em armazenamento comum. Enforced: `apps/mobile/src/auth.ts` `ACCESS_KEY`.
  - I43 Sessão do console master no web fica em `sessionStorage` e é enviada apenas via `X-System-Token`. Enforced: `apps/web/lib/system-api.ts` `TOKEN_KEY`.
  - I44 Páginas públicas/PWA usam apenas rotas públicas por slug/token e não carregam credenciais de serviço no bundle. Enforced: `apps/web/app/cliente/[slug]/manifest/route.ts` `GET` (rota pública sem segredos).
- sinks: renderização DOM/React, armazenamento local/sessão/seguro, chamadas fetch à API, service worker/PWA cache, navegação para links de agendamento/check-in.

### S10 Infraestrutura, banco, configuração e deploy
- paths: `infra/**`, `.github/workflows/**`, `services/api/migrations/**`, `services/api/Dockerfile`, `apps/web/Dockerfile`, `Makefile`, `.env.example`, `services/api/app/core/config.py`, `services/api/app/db/**`, `services/api/app/main.py`, `services/api/app/api/routes/health.py`
- reached by: P7, P4 (console depende da stack), todos os principais via tráfego roteado
- input: arquivos `.env`/variáveis do Portainer e GitHub secrets, Docker Compose/Traefik, migrations Alembic, imagens de container, scripts de bootstrap/deploy/backup/restore, requisições HTTP/HTTPS no edge.
- invariants:
  - I45 Runtime da API conecta com role `major_app` criado como `NOSUPERUSER` e `NOBYPASSRLS`; migrations usam `MIGRATION_DATABASE_URL` owner. Enforced: `infra/postgres/init/01-init-rls-roles.sh` `NOBYPASSRLS`.
  - I46 Tabelas de tenant têm RLS habilitada e forçada (`ENABLE` + `FORCE ROW LEVEL SECURITY`) com política por `app.current_tenant_id`; `audit_logs` revoga UPDATE/DELETE para `major_app`. Enforced: `services/api/migrations/versions/0001_tenants_users_rls.py` `tenants_tenant_isolation`.
  - I47 PostgreSQL e Redis não publicam portas no host em produção; apenas Traefik expõe HTTP/HTTPS e `storage.<domínio>` passa pelo Traefik com headers de segurança/rate limit. Enforced: `infra/compose/docker-compose.prod.yml` `major-storage`.
  - I48 Traefik aplica TLS, headers de segurança e rate limits distintos para API/web/link público. Enforced: `infra/traefik/dynamic.yml` `api-rate-limit`.
  - I49 Health check `/health` é público e não expõe configuração/segredos. Enforced: `services/api/app/api/routes/health.py` `health`.
- sinks: exposição de portas/domínios, leitura de segredos/env, execução de scripts root/deploy/backup, criação de containers, aplicação de migrations/RLS, roteamento TLS.

## Global invariants
- G1 Isolamento multi-tenant é garantido por RLS forçada no PostgreSQL, contexto definido por transação (`SET LOCAL` parametrizado) e role runtime sem bypass. Enforced: `services/api/app/db/rls.py` `set_tenant_context`.
- G2 Toda requisição autenticada valida JWT, denylist/revogação Redis, existência do tenant e bloqueio financeiro antes de executar o handler. Enforced: `services/api/app/core/auth/dependencies.py` `get_current_principal`.
- G3 Papéis são verificados por dependências RBAC reutilizáveis (`require_roles`, `require_ai_inbox`) e nunca por confiança em campo enviado pelo cliente. Enforced: `services/api/app/core/auth/dependencies.py` `require_roles`.
- G4 Tenant inativo ou billing BLOCKED/CANCELED é negado em login/tokens, canais públicos, check-in, WhatsApp, IA, automações e workers. Enforced: `services/api/app/modules/billing/access.py` `ensure_tenant_access`.
- G5 Respostas públicas e telas de espera minimizam PII e não expõem score/bloqueio; COLLABORATOR recebe telefone mascarado. Enforced: `services/api/app/api/schemas/public_booking.py` `PublicAppointmentResponse`.
- G6 Entradas externas assinadas usam HMAC em tempo constante e falham fechadas: webhook Meta (`X-Hub-Signature-256`) e endpoints internos (`X-Internal-Token`). Enforced: `services/api/app/core/meta_signature.py` `verify_meta_signature`.
- G7 URLs pré-assinadas de storage expiram (padrão 60s), são vinculadas a ação/chave e o bucket é privado. Enforced: `services/api/app/core/storage.py` `LocalStorage._verify`.
- G8 MAJOR IA recebe dados pseudonimizados pelo `PiiVault`, ferramentas só usam `RunContext` do backend e respostas restauradas são validadas. Enforced: `services/api/app/modules/ai/privacy.py` `PiiVault.redact_text`.
- G9 Ações sensíveis geram `AuditLog` imutável (`who`, `role`, `when`, `ip`, `action`, `resource_id`). Enforced: `services/api/app/core/audit.py` `record_audit`.
- G10 Dinheiro é tratado com `Decimal` no backend e serializado como string com 2 casas em exportações/APIs. Enforced: `services/api/app/modules/tenants/export.py` `_value`.
- G11 Tokens e chaves sensíveis (JWT, sessão master, reset/convite, tokens Meta, chaves Groq) usam TTL e/ou cifragem em repouso e nunca são logados. Enforced: `services/api/app/core/crypto.py` `encrypt_text`.
