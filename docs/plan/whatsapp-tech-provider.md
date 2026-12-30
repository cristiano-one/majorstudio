# WhatsApp real — Tech Provider (Embedded Signup)

> Modelo escolhido: **Tech Provider**. Cada clínica conecta a própria conta
> WhatsApp Business e cadastra o próprio cartão na Meta. A Major Studio não intermedeia
> custos de mensagem nem concentra um número único, evitando que o bloqueio de
> uma clínica afete as demais.

## O que está implementado

- Embedded Signup v4 no painel `/configuracoes/whatsapp`.
- Troca do `code` por business token no servidor.
- Inscrição do app no WABA (`subscribed_apps`).
- Registro do número na Cloud API com PIN de 6 dígitos (two-step verification).
- Token e PIN cifrados com `ENCRYPTION_KEY`; nunca retornados pela API.
- Webhook oficial `GET/POST /api/v1/whatsapp/webhook`:
  - verificação `hub.challenge` (falha fechada se `WHATSAPP_VERIFY_TOKEN` vazio);
  - assinatura `X-Hub-Signature-256` em tempo constante com o App Secret
    (falha fechada se `WHATSAPP_APP_SECRET` vazio);
  - roteamento por `phone_number_id` via função `SECURITY DEFINER`;
  - resposta rápida `200` apenas enfileirando o job `whatsapp.inbound` na fila
    Redis do tenant;
  - dedupe por `phone_number_id:message_id` no Redis (TTL padrão
    `QUEUE_DEDUPE_TTL_SECONDS=86400`) e fallback idempotente por `external_id`
    no banco (`uq_ai_messages_tenant_external_id`);
  - se a fila estiver indisponível, responde `503` para a Meta reenviar (o
    dedupe evita duplicar mensagens já enfileiradas).
- Worker de fila (`python -m app.workers.queue`, serviço `worker` no compose de
  produção) consome as filas `tenant:{tenant_id}:queue:{nome}` com contexto RLS
  do tenant, retry (`QUEUE_MAX_ATTEMPTS`), lock com TTL e dead-letter por
  tenant. O processamento (MAJOR IA, persistência, janela 24h e envio) roda fora
  do webhook.
- Janela de atendimento de 24h (`AiConversation.last_inbound_at`):
  - dentro da janela, respostas humanas e automações usam texto livre;
  - fora da janela, automações enviam template Meta aprovado quando configurado
    na régua; sem template a execução fica `SKIPPED` com erro
    `Fora da janela 24h: template aprovado não configurado`;
  - mensagem humana e aprovação pelo painel fora da janela retornam `409`
    (`Janela de 24 horas encerrada: use um template aprovado.`);
  - crédito de aniversário é criado normalmente, mas o aviso em texto livre só
    é enviado dentro da janela (não há fallback de template nesse aviso).
- Templates Meta por régua de automação (`meta_template_name`,
  `meta_template_language`, `meta_template_params`), editáveis na UI web.
- Consentimento/opt-out LGPD:
  - novos clientes nascem com `whatsapp_opt_in=false` (valores já gravados são
    preservados pela migration `0048_whatsapp_consent_optout`);
  - painel registra `whatsapp_opt_in_at`, `whatsapp_opt_out_at`,
    `whatsapp_consent_source` (`PANEL`) e `whatsapp_consent_terms_version`
    (`v1`), com auditoria `client.whatsapp_consent` / `client.contact_preferences`;
  - inbound com `PARAR`, `SAIR`, `STOP`, `UNSUBSCRIBE`, `DESCADASTRAR` ou
    frases equivalentes desliga o opt-in, pausa automações, registra
    `whatsapp_opt_out_at` / source `WHATSAPP`, audita `client.whatsapp_opt_out`
    (ator `SYSTEM`, sem telefone/texto no details) e responde a confirmação
    sem chamar a MAJOR IA;
  - automações e aviso de aniversário respeitam opt-in, pausa, bloqueio e a
    janela de 24h.
- RLS na tabela `tenant_whatsapp_accounts` e RBAC:
  - `OWNER` conecta/desconecta;
  - `OWNER` e `ADMIN` visualizam;
  - `COLLABORATOR` não acessa.
- Simulador local em `/major-ia` continua funcionando sem Meta.

Fluxo:

```text
Cliente WhatsApp
  -> Meta Cloud API
  -> POST /api/v1/whatsapp/webhook (assinado, responde 200 rápido)
  -> resolve tenant pelo phone_number_id (SECURITY DEFINER)
  -> enfileira job whatsapp.inbound em tenant:{id}:queue:default (dedupe por message_id)
  -> worker consome com RLS do tenant
  -> MAJOR IA grava conversa e verifica janela 24h / opt-out
  -> resposta enviada com o token da clínica
  -> aparece em /major-ia
```

## 1. Configurar o app na Meta

1. Crie/abra um app em <https://developers.facebook.com/apps>.
2. Adicione o produto **WhatsApp**.
3. Aceite os termos de **Tech Provider** (quando solicitado).
4. Em **App settings > Basic**, copie:
   - **App ID** → `WHATSAPP_APP_ID`
   - **App Secret** → `WHATSAPP_APP_SECRET`
5. Em **Facebook Login for Business > Settings**, habilite:
   - Client OAuth login
   - Web OAuth login
   - Enforce HTTPS
   - Embedded Browser OAuth Login
   - Strict Mode for redirect URIs
   - Login with the JavaScript SDK
6. Ainda em **Facebook Login for Business > Settings**, adicione o domínio
   público usado no teste em **Allowed domains** e **Valid OAuth redirect URIs**.
   Em produção use `https://app.<domínio>` (e o domínio raiz se aplicável);
   em desenvolvimento, o túnel `xxxxx.trycloudflare.com`.
7. Em **Facebook Login for Business > Configurations**, crie uma configuração:
   - use o template **WhatsApp Embedded Signup Configuration With 60
     Expiration Token** ou crie uma configuração v4 com login variation
     **Embedded Signup** e o produto **Cloud API**;
   - copie o **Configuration ID** → `WHATSAPP_CONFIG_ID`.

## 2. Configurar o webhook na Meta

Em **WhatsApp > Configuration**:

- **Callback URL**:
  `https://api.<domínio>/api/v1/whatsapp/webhook`
  (em produção o caminho direto na API é o recomendado; o apex
  `https://<domínio>/api/v1/whatsapp/webhook` também funciona via proxy do web,
  e o túnel local usa `https://xxxxx.trycloudflare.com/api/v1/whatsapp/webhook`).
- **Verify token**: o mesmo valor de `WHATSAPP_VERIFY_TOKEN`.
- Clique em **Verify and save**. A Meta faz `GET` com `hub.mode=subscribe`,
  `hub.verify_token` e `hub.challenge`; a API devolve o challenge em texto puro.
- Inscreva os campos:
  - `messages` (mensagens e status);
  - `account_update` (exigido no onboarding de Tech Provider).

Sem HTTPS público com certificado válido a Meta não valida o webhook. Para
desenvolvimento, use o túnel abaixo.

## 3. Variáveis de ambiente

No `.env` da API (nunca comite):

```env
WHATSAPP_ENABLED=true
WHATSAPP_PROVIDER=meta
WHATSAPP_GRAPH_VERSION=v27.0
WHATSAPP_APP_ID=...
WHATSAPP_APP_SECRET=...
WHATSAPP_CONFIG_ID=...
WHATSAPP_VERIFY_TOKEN=...
```

`WHATSAPP_ENABLED=false` apenas esconde a aba Meta do painel (útil antes da
aprovação); não desliga o webhook já cadastrado na Meta.

Para o link mágico de agendamento abrir no celular, ajuste também:

```env
PUBLIC_BOOKING_BASE_URL=https://SEU-DOMINIO-PUBLICO
WEB_BASE_URL=https://SEU-DOMINIO-PUBLICO
```

Reinicie a API depois de alterar.

## 4. Teste local com túnel HTTPS

O web (`:3000`) faz proxy de `/api/v1/*` para a API (`:8010`), então um único
túnel para a porta 3000 resolve Embedded Signup e webhook:

```bash
make whatsapp-tunnel
```

O comando usa o Cloudflare Quick Tunnel e imprime uma URL
`https://xxxxx.trycloudflare.com`.

1. Coloque essa URL em **Allowed domains** e **Valid OAuth redirect URIs** na
   Meta.
2. Use `https://xxxxx.trycloudflare.com/api/v1/whatsapp/webhook` como Callback
   URL.
3. Defina `PUBLIC_BOOKING_BASE_URL` e `WEB_BASE_URL` com a mesma URL.
4. Reinicie a API e, se estiver testando processamento real, suba também o
   worker da fila (`cd services/api && uv run python -m app.workers.queue`).
5. Abra `https://xxxxx.trycloudflare.com/configuracoes/whatsapp`.

O Quick Tunnel é temporário: cada execução gera uma URL nova e exige atualizar
a Meta.

## 5. Usar o sandbox da Meta

1. No App Dashboard, abra **WhatsApp > Quickstart > Access Partner Tools**.
2. Clique em **Claim sandbox account**.
3. Entre no Embedded Signup da Major Studio com o **mesmo desenvolvedor** que reivindicou
   o sandbox.
4. Selecione os ativos do sandbox e conclua.
5. O sandbox permite enviar para até 5 destinatários verificados; ele expira em
   90 dias.
6. Cadastre o cartão da clínica no WhatsApp Manager quando for usar produção.

## 6. Validar uma conversa real

1. Acesse `/configuracoes/whatsapp` como `OWNER`.
2. Defina um PIN de 6 dígitos e clique em **Conectar WhatsApp**.
3. Conclua o fluxo da Meta.
4. Confirme o status **conectado** e o registro na Cloud API.
5. Do seu celular, envie uma mensagem para o número conectado:
   - `Oi, quero agendar um horário`
   - `Quais os preços?`
   - `Meus agendamentos`
6. A resposta da MAJOR IA deve chegar no WhatsApp (o webhook enfileira e o
   worker processa; o atraso máximo padrão é o `QUEUE_POLL_INTERVAL_SECONDS=5`).
7. A conversa aparece em `/major-ia`, com histórico e opção de takeover humano.
8. Teste a janela de 24h: force uma conversa com `last_inbound_at` > 24h (ou
   aguarde) e confirme que mensagem humana do painel retorna `409` e que uma
   automação sem template fica `SKIPPED`; com template configurado, a Meta
   recebe o payload `type=template` com nome/idioma/parâmetros.
9. Teste o opt-out: envie `PARAR` de um número de teste e confirme a resposta de
   confirmação, o cliente com `whatsapp_opt_in=false`/`automation_paused=true`
   e o `AuditLog` `client.whatsapp_opt_out`.

A Meta permite resposta livre dentro da janela de atendimento de 24h após a
mensagem do cliente. Mensagens iniciadas pela clínica fora dessa janela exigem
template aprovado; veja a configuração na seção 10 e o deploy na seção 8.

## 7. Diagnóstico rápido

| Sintoma | Verifique |
| :--- | :--- |
| “Integração não configurada” | `WHATSAPP_APP_ID`, `WHATSAPP_CONFIG_ID`, `WHATSAPP_APP_SECRET` e reinício da API |
| Popup não abre | domínio HTTPS em Allowed domains; SDK bloqueado; config ID v4 |
| `502` ao conectar | App Secret, Config ID, code expirado (troque imediatamente), permissões |
| Webhook não valida (`GET`) | `WHATSAPP_VERIFY_TOKEN` igual ao da Meta, URL HTTPS e certificado válido |
| Webhook responde `403` | `WHATSAPP_APP_SECRET` ausente/errado ou assinatura `X-Hub-Signature-256` inválida |
| Webhook responde `503` | Redis/fila indisponível; a Meta reenviará preservando o dedupe |
| Webhook retorna `200` mas não responde | `worker` está rodando? Fila `tenant:{id}:queue:default` acumulando? `subscribed_apps` executado? token válido? |
| Mensagem não chega no `/major-ia` | `phone_number_id` desconhecido, tenant inativo, worker parado ou job em dead-letter (`tenant:{id}:queue:default:dead`) |
| Resposta não sai | token expirado/revogado, número sem pagamento ou janela de 24h fechada |
| Automação `SKIPPED` fora da janela | configure `meta_template_name`/idioma/parâmetros na régua (seção 10) |
| Mensagem humana retorna `409` | janela 24h fechada: use template aprovado (automação/API) ou aguarde inbound do cliente |
| Cliente não recebe automação | `whatsapp_opt_in=false`, `automation_paused=true` ou `is_blocked=true` |
| Registro “não confirmado” | número já registrado (pode funcionar) ou PIN inválido; reconecte |

## 8. Deploy de produção + liberação Meta (item 6)

Checklist objetivo (ordem recomendada):

### 8.1 DNS e TLS

- [ ] Apontar registros DNS para o IP do servidor:
  - `<domínio>` (apex) e `app.<domínio>` → web/landing e painel;
  - `api.<domínio>` → API/webhook Meta;
  - `storage.<domínio>` → S3 privado do SeaweedFS para URLs pré-assinadas de
    anexos no app mobile e no web;
  - opcional `*.<domínio>` → subdomínio por clínica (exige overlay TLS
    wildcard `docker-compose.tls-dns.yml` e `CF_DNS_API_TOKEN` com `DNS:Edit`).
- [ ] Portas 80 e 443 abertas (Traefik redireciona HTTP → HTTPS; certificado
      Let's Encrypt HTTP-01).
- [ ] Sem wildcard, certificados separados para `app.<domínio>`,
      `api.<domínio>` e `storage.<domínio>` são emitidos pelo Traefik.

### 8.2 `.env` obrigatório (produção)

Use `infra/.env.prod.example` como referência e o `bootstrap-server.sh` para
gerar os segredos (arquivo `chmod 600`, nunca versionar). Os placeholders
`CHANGE_ME` do exemplo devem ser substituídos por valores reais (o bootstrap
gera todos os segredos aleatórios):

- [ ] Base/domínio/imagens: `DOMAIN_BASE`, `ACME_EMAIL`, `API_IMAGE`,
      `WEB_IMAGE`, `IMAGE_TAG`.
- [ ] Banco/Redis: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`,
      `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD` (distinto do owner),
      `POSTGRES_SYSTEM_USER` (`major_system`, role `NOLOGIN BYPASSRLS` sem
      senha/login, dona das funções `SECURITY DEFINER` da migration `0057`),
      `DATABASE_URL` (role `major_app`, sem bypass RLS; usada por API, worker e
      scheduler) e `MIGRATION_DATABASE_URL` (owner `major`, usada só no serviço
      one-off `migrate`), `REDIS_PASSWORD`, `REDIS_URL`. Não existe role de
      login `major_system`, `SYSTEM_DATABASE_URL` nem
      `POSTGRES_SYSTEM_PASSWORD`.
- [ ] App/segurança: `APP_ENV=production`, `APP_SECRET_KEY`, `ENCRYPTION_KEY`,
      `JWT_SECRET_KEY`, `INTERNAL_API_TOKEN` (obrigatório; bootstrap gera 48
      chars), `WEB_BASE_URL` (compose define `https://app.${DOMAIN_BASE}`;
      sobrescreva se o painel tiver outro domínio),
      `PUBLIC_BOOKING_BASE_URL` (compose define `https://${DOMAIN_BASE}`).
- [ ] `SYSTEM_ADMIN_PASSWORD` (opcional; vazio mantém o console `/sistema` em
      `503`; preencha manualmente se for usar) e `SYSTEM_STEP_UP_SECRET`
      (obrigatório; bootstrap gera 64 chars; injetado somente no serviço
      `api`; a API rejeita placeholder em produção). O step-up token é gerado
      no servidor com `infra/scripts/system-step-up.sh <action> <tenant_uuid>`
      e colado no painel `/sistema` (padrão 60s, uso único, vinculado à
      ação/tenant, header `X-System-Step-Up-Token`).
- [ ] WhatsApp/Meta: `WHATSAPP_ENABLED=true`, `WHATSAPP_PROVIDER=meta`,
      `WHATSAPP_GRAPH_VERSION=v27.0`, `WHATSAPP_APP_ID`,
      `WHATSAPP_APP_SECRET`, `WHATSAPP_CONFIG_ID`,
      `WHATSAPP_VERIFY_TOKEN` (gerado pelo bootstrap; use exatamente o mesmo na
      Meta). `WHATSAPP_TEST_NUMBER_ENABLED` deve ficar ausente/`false`.
- [ ] Pagamentos: `PAYMENT_PROVIDER` real definido (`mock` é proibido pelo
      compose e pela API em produção); `PAYMENT_WEBHOOK_SECRET` gerado.
- [ ] Storage/SeaweedFS: `STORAGE_PROVIDER=s3`, `STORAGE_BUCKET=major-private`,
      `STORAGE_REGION=us-east-1`, `STORAGE_ENDPOINT=http://seaweedfs:8333`,
      `STORAGE_PUBLIC_ENDPOINT=https://storage.<domínio>` (URLs pré-assinadas de
      anexos no celular/web; o compose usa esse valor por padrão),
      `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY` (credenciais S3 do
      SeaweedFS interno); bucket criado no startup pelo entrypoint do `seaweedfs`.
- [ ] SMTP: `EMAIL_PROVIDER=smtp`, `SMTP_HOST`, `SMTP_PORT` (587),
      `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` (`noreply@<domínio>`) — sem
      isso convites/redefinições caem no fallback de log.
- [ ] `AI_PROVIDER`/`AI_API_KEY`/`WHISPER_*` podem ficar vazios: chaves de IA
      são cadastradas por clínica na UI.
- [ ] Opcional: `SENTRY_DSN`, `BACKUP_WEBHOOK_ALERT_URL`,
      `BACKUP_HEALTHCHECK_URL`, `STORAGE_BACKUP_ENDPOINT`.

### 8.3 Bootstrap, deploy, Portainer e migrations

- [ ] `sudo ./infra/scripts/bootstrap-server.sh --domain <domínio> --email <email> --repo <repo>`
      (gera `/opt/major-studio/.env`, SeaweedFS, cron de backup).
- [ ] Preencher manualmente no `.env` do servidor: `WHATSAPP_APP_ID`,
      `WHATSAPP_APP_SECRET`, `WHATSAPP_CONFIG_ID`, credenciais SMTP e, se
      aplicável, `SYSTEM_ADMIN_PASSWORD` (o `SYSTEM_STEP_UP_SECRET` já é gerado
      pelo bootstrap; o token de step-up é gerado sob demanda via
      `sudo -u major ./infra/scripts/system-step-up.sh <action> <tenant_uuid>`).
- [ ] Validar compose: `docker compose --env-file .env -f infra/compose/docker-compose.prod.yml config -q`.
- [ ] Produção via Portainer: stack com compose path
      `infra/compose/docker-compose.prod.yml` (ou adicionar
      `infra/compose/docker-compose.tls-dns.yml`), branch `main`, variáveis
      copiadas do `/opt/major-studio/.env`, **Pull and redeploy**.
- [ ] Migrations: serviço one-off `migrate` com `MIGRATION_DATABASE_URL`
      (`docker compose --env-file .env -f infra/compose/docker-compose.prod.yml
      --profile migrations run --rm --no-deps migrate`; no deploy CLI o
      `deploy.sh` executa automaticamente). Confirmar a head atual do Alembic
      aplicada (inclui `0047_whatsapp_window_templates`,
      `0048_whatsapp_consent_optout` e `0057` — funções `SECURITY DEFINER` e
      `major_system NOLOGIN BYPASSRLS`). Em volume existente, rodar também o
      init idempotente do Postgres.
- [ ] Subir/confirmar `traefik`, `api`, `web`, `worker`, `scheduler`,
      `postgres`, `redis`, `seaweedfs` (volume `major_seaweedfsdata`); bucket
      criado no startup do `seaweedfs`.
- [ ] Confirmar healthchecks: `api` (`/health`), `web` (`/`), `postgres`,
      `redis`, `seaweedfs` (`/readyz` na porta 8333).
- [ ] Conferir logs: `worker` conectado ao Redis consumindo
      `tenant:*:queue:*`; `scheduler` executando `birthday_credits,automations`.

### 8.4 Validar HTTPS e o webhook na Meta

- [ ] `curl -I https://app.<domínio>` e `curl -I https://api.<domínio>/health`
      retornam `200` com certificado válido (sem aviso TLS).
- [ ] Testar o challenge manualmente:
      `curl "https://api.<domínio>/api/v1/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=$WHATSAPP_VERIFY_TOKEN&hub.challenge=teste"` → deve devolver `teste` (e `403` com token errado).
- [ ] Na Meta (**WhatsApp > Configuration**):
  - Callback URL `https://api.<domínio>/api/v1/whatsapp/webhook`;
  - Verify token igual ao `WHATSAPP_VERIFY_TOKEN`;
  - clicar **Verify and save**;
  - inscrever campos `messages` e `account_update`.
- [ ] Em **Facebook Login for Business > Settings**, incluir
      `https://app.<domínio>` (e `https://<domínio>` se usar apex) em Allowed
      domains / Valid OAuth redirect URIs.
- [ ] Confirmar que o POST real chega com `200`, gera job na fila e é
      processado pelo `worker` (sem `403`/`503`/`500`).

### 8.5 Liberação do app na Meta

- [ ] Business Verification concluída (Portfólio empresarial verificado).
- [ ] Política de privacidade e instrução de exclusão de dados publicadas em
      URLs HTTPS públicas.
- [ ] Tech Provider aceito/configurado no app.
- [ ] App Review com **Advanced Access** para `whatsapp_business_management` e
      `whatsapp_business_messaging` (e permissões de Embedded Signup usadas).
- [ ] App em **Live** (fora do modo Development).
- [ ] Limite de onboarding ciente: padrão de 10 novos WhatsApp Accounts por 7
      dias (aumenta conforme verificações/qualidade).
- [ ] Templates aprovados no WhatsApp Manager: criar os templates com o mesmo
      nome, idioma (`pt_BR` etc.) e quantidade/ordem de variáveis do corpo.
- [ ] Configurar cada régua em **Configurações → Automações**:
      `meta_template_name`, `meta_template_language` e `meta_template_params`
      (veja seção 10).

### 8.6 Teste com número real e monitoramento

- [ ] `OWNER` conecta o número de produção via `/configuracoes/whatsapp`
      (cartão cadastrado na conta Meta da clínica) e valida o status conectado.
- [ ] Enviar mensagens reais de outro celular e confirmar respostas no WhatsApp
      e no `/major-ia`.
- [ ] Validar fora da janela 24h: automação com template aprovado chega; sem
      template fica `SKIPPED`; mensagem humana retorna `409`.
- [ ] Validar opt-out (`PARAR`) e reativação via painel (reativar opt-in e
      também despausar automação, pois são preferências separadas).
- [ ] Monitorar no WhatsApp Manager: qualidade do número, limites de
      mensageria, templates rejeitados e status de pagamento.
- [ ] Monitorar na Major Studio: logs do `api`/`worker`, fila `tenant:*:queue:*` e
      dead-letter `tenant:*:queue:*:dead`, erros de webhook, `quality_rating` da
      conexão.
- [ ] Rotacionar tokens conforme expiração (Embedded Signup com expiração de
      60 dias ou token de usuário do sistema, quando aplicável) e manter o
      App Secret fora de logs.
- [ ] Observação de rate limit: o middleware `api-rate-limit@file` do Traefik
      aplica 30 req/s (burst 60) por IP; para picos de webhook, considere rota
      exclusiva ou ajuste do limite.

## 9. Modo homologação — número de teste Meta

Para testar mensagens reais sem Embedded Signup/Tech Provider aprovado, o
backend aceita uma conexão manual com o **número de teste** do app Meta. É um
recurso de desenvolvimento/homologação, bloqueado em produção e exibido apenas
para `OWNER` quando habilitado.

No `.env` da API (ambiente de dev/staging):

```env
WHATSAPP_TEST_NUMBER_ENABLED=true
```

Reinicie a API. Em **Configurações → WhatsApp** aparece a seção
**“Homologação — número de teste Meta”**. Preencha:

- **Phone Number ID** do número de teste (ex.: `1508797265648066`);
- **WABA ID / ID da conta de mensagens** exibido na Meta;
- **Token de acesso** gerado na Meta em **Casos de uso > Conectar no WhatsApp >
  Etapa 1. Experimente** (nunca é exibido novamente; fica cifrado no banco).

O endpoint `POST /api/v1/whatsapp/test-connection` valida token/número na Graph
API, inscreve o app no WABA, salva a conexão com `is_test_connection = true`,
cifra o token e gera `AuditLog` (`whatsapp.test_connection`). Com a flag
desligada (ou `APP_ENV=production`), a rota retorna `403` e a seção não aparece.
O webhook e o envio usam o mesmo caminho da conexão real.

Passos: adicione e verifique seu celular como destinatário de teste na Meta,
conecte o número de teste na Major Studio, envie um “Oi” do celular para o número de
teste e acompanhe a resposta em `/major-ia`. Limitações: o número de teste envia
apenas para destinatários verificados e o token temporário expira (renove ou
use token de usuário do sistema); essa conexão não substitui o Embedded Signup
de produção.

## 10. Templates, janela 24h e consentimento (operação)

### 10.1 Configurar templates nas automações

Em **Configurações → Automações**, cada régua tem:

- `meta_template_name`: nome exato do template aprovado na Meta (até 128
  caracteres);
- `meta_template_language`: código de idioma da Meta, padrão `pt_BR` (até 16
  caracteres);
- `meta_template_params`: variáveis do corpo separadas por vírgula, na ordem
  exata dos `{{1}}`, `{{2}}`, ... do template aprovado. Ex.:
  `first_name,service,date,time`.

Variáveis permitidas: `client_name`, `first_name`, `phone`, `service`,
`collaborator`, `date` (`dd/mm/aaaa`), `time` (`HH:MM`), `checkin_url`,
`checkin_link`. Chaves vazias ou desconhecidas são rejeitadas (`422`). O envio
suporta apenas parâmetros de corpo (sem header/botões); o template na Meta deve
ser criado nesse formato e com a mesma quantidade de variáveis. A API envia
`language.code` conforme configurado.

Comportamento na execução:
- dentro da janela de 24h (existe inbound nos últimos 24h): envia o texto livre
  renderizado da régua (`template`);
- fora da janela: envia o template aprovado configurado; sem
  `meta_template_name`, marca `SKIPPED` com
  `Fora da janela 24h: template aprovado não configurado`; falha de envio na
  Meta marca `FAILED`;
- cliente sem `whatsapp_opt_in`, com `automation_paused` ou `is_blocked`:
  `SKIPPED` com `Preferência de contato do cliente` ou
  `Cliente bloqueado para atendimento`.

### 10.2 Regras de 24h fora das automações

- Mensagens humanas (`POST /ai/conversations/{id}/messages`) e aprovações
  (`POST /ai/conversations/{id}/approve`) em conversa WhatsApp fora da janela
  retornam `409` sem gravar/enviar a mensagem. O painel ainda não compõe
  templates manualmente.
- A MAJOR IA responde sempre a um inbound (que reabre a janela); o opt-out
  também responde à mensagem recebida.
- O crédito de aniversário é criado mesmo fora da janela, mas o aviso em texto
  livre só é enviado se o cliente tiver opt-in, não estiver pausado/bloqueado e
  houver inbound nos últimos 24h; não há envio de template para esse aviso.

### 10.3 Consentimento e opt-out

- Novos clientes começam com `whatsapp_opt_in=false`. O painel registra
  consentimento (timestamps, source `PANEL`, versão dos termos `v1`) e auditoria
  `client.whatsapp_consent`; alterações de preferência geram
  `client.contact_preferences`.
- Inbound contendo palavra-chave isolada `PARAR`, `SAIR`, `STOP`,
  `UNSUBSCRIBE`, `DESCADASTRAR` ou frases como `remover meu numero`,
  `nao quero receber`, `parar mensagens`, `sair da lista`, `pare de enviar`,
  `cancelar mensagens` (sem acento, case-insensitive) é tratado como opt-out:
  desliga `whatsapp_opt_in`, define `automation_paused=true`, grava
  `whatsapp_opt_out_at`/source `WHATSAPP`, audita `client.whatsapp_opt_out` e
  envia a confirmação sem chamar a IA. Se o telefone não existia como cliente,
  cria o registro mínimo `Contato WhatsApp`.
- Reativar o opt-in pelo painel registra novo `whatsapp_opt_in_at` e limpa
  `whatsapp_opt_out_at`, mas **não** limpa `automation_paused`: o operador deve
  retomar as automações no toggle separado.
- Mensagens transacionais de clientes (inbound) continuam sendo atendidas pela
  MAJOR IA mesmo com opt-in desligado; o opt-out bloqueia automações/avisos
  proativos.

## 11. Limitações atuais

- Somente mensagens de texto, botões e respostas rápidas são interpretadas.
- Áudio, imagem, documento e localização são ignorados (webhook responde 200 e
  não enfileira).
- Coexistência com o WhatsApp Business app não está habilitada nesta versão.
- Templates são suportados apenas em automações (parâmetros de corpo); não há
  composição manual de template no painel.
- O aviso de crédito de aniversário não usa template fora da janela 24h.
- Falha no envio da resposta pelo WhatsApp é logada, mas o handler não relança
  erro para retry do job; o histórico do painel pode mostrar a resposta mesmo
  se a Meta a recusou.
- O `worker` consome a fila por polling (`QUEUE_POLL_INTERVAL_SECONDS`,
  padrão 5s); não é entrega em tempo real.
- Jobs que falham definitivamente ficam na dead-letter do tenant
  (`tenant:{id}:queue:{nome}:dead`) sem TTL e mantêm o payload com telefone e
  texto da mensagem; monitore e limpe conforme a política de retenção de PII.
  O Redis é interno, com senha e AOF, e as chaves são prefixadas por tenant.
- `api-rate-limit@file` do Traefik limita 30 req/s por IP na API (inclui o
  webhook); monitore picos e ajuste se necessário.
