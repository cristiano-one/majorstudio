# Status atual — Major Studio

> Atualizado em 28/12/2026. Referência rápida para retomada.

## Web operacional

Concluído:

- login, cadastro, recuperação de senha e convite;
- perfis de negócio e console master;
- agenda em calendário e ações de status;
- clientes, prontuário, LGPD, créditos e preferências de contato (opt-in/out e pausa);
- catálogo, pacotes, estoque e equipe;
- assinaturas e link público com autoatendimento completo (confirmar, cancelar, reagendar, créditos/cotas e check-in), com nome digitado válido apenas para o agendamento criado (sem renomear o cadastro canônico nem o histórico do telefone);
- financeiro, DRE, folha, dízimo e comissões;
- financeiro operacional para ADMIN (lançamentos, comissões e vendas), mantendo fluxo de caixa, DRE, contas/saldos, folha, dízimo, repasses e exportação exclusivos do Dono;
- repasses de parceiros/MEI: regras de verba por vínculo trabalhista, categoria financeira própria (sem misturar com folha), resumo, extrato individual, prestação de contas em CSV e auditoria;
- MAJOR IA, persona, aprovação e aniversários;
- comanda digital, check-in e NFS-e mock;
- automações/CRM com worker, scheduler e fila Redis (inclui lembrete automático de check-in 1h antes com link público);
- WhatsApp Tech Provider/Embedded Signup por clínica, com webhook oficial assíncrono (fila Redis + worker, dedupe por `message_id`), janela de 24h com templates Meta configuráveis nas automações, bloqueio `409` de texto humano fora da janela e consentimento/opt-out LGPD;
- agente MAJOR IA com Groq por clínica (chave cifrada e teste de conexão);
- MAJOR IA no WhatsApp com agente PydanticAI + tools (serviços, disponibilidade booleana e link mágico) e `PiiVault`/pseudonimização;
- MAJOR IA: lançamento de despesa por rascunho confirmado (Fase F);
- painel/TV de sala de espera com minimização de PII;
- tema claro/escuro/sistema e cor primária do tenant em web e mobile para todos os papéis;
- fundação i18n com padrão `pt-BR` e opções `en-US`/`es-ES`, locale por clínica e seletor em Configurações → Aparência (login, sidebar, comissões, aparência e fluxo principal do link público traduzidos; demais telas/mensagens do backend seguem em extração incremental);
- landing de vendas em `/`;
- console master do provedor com perfis de negócio, cobrança SaaS manual (plano, valor, vencimento, carência, histórico de pagamentos, liberação manual temporária, bloqueio/desbloqueio e cancelamento/reativação) e bloqueio automático por inadimplência no scheduler, com enforcement em login/tokens, canais públicos, check-in, WhatsApp, IA, automações e workers, auditoria e RLS;
- configurações em submenus.

Pendências comerciais/externas:

- gateway de pagamento real para cobrança automática SaaS e NFS-e das mensalidades (o console master já registra pagamentos e aplica carência/bloqueio manual ou automático);
- checkout/trial self-service;
- gateway real;
- NFS-e real;
- deploy de produção (servidor, domínio, DNS/TLS e stack no Portainer);
- liberação do app na Meta (Business Verification, Tech Provider, App Live, App Review/Advanced Access e templates aprovados);
- push notifications mobile e build EAS/APK assinado.

## Mobile

Concluído:

- login e sessão com biometria (código; validação em aparelho físico depende build);
- Início com resumo e check-ins;
- agenda com ação de check-in;
- clientes/score/prontuário;
- **Atendimento/secretária**: inbox, aprovações, takeover, respostas e check-ins;
- comanda digital;
- financeiro/caixa operacional (OWNER e ADMIN; saldos, fluxo de caixa e relatórios exclusivos do OWNER);
- automações (regras, templates, execução e histórico);
- equipe;
- perfil/comissão;
- tema claro/escuro/sistema e cor do tenant para todos os papéis.

Pendente:

- push notifications;
- build EAS/APK assinado em aparelho.

O acesso ao atendimento no mobile é controlado por `can_manage_ai_inbox`,
liberado em `/equipe`. Detalhes em [`atendimento-mobile.md`](atendimento-mobile.md).

## WhatsApp — como testar

### 1. Mock local (gratuito, agora)

Não precisa de Meta.

- `WHATSAPP_PROVIDER=mock` (padrão).
- Use o simulador na central `/major-ia`: escolha um telefone, envie a mensagem e
  veja a resposta da MAJOR IA, a conversa e o takeover/legal.
- Alternativa técnica:
  `POST /api/v1/ai/whatsapp/webhook` com `X-Internal-Token`.
- O mock **não envia mensagem real**; ele registra a conversa e devolve a
  resposta no painel.

### 2. WhatsApp real por clínica (Tech Provider)

Implementado em `/configuracoes/whatsapp`:

- Embedded Signup v4;
- troca do code por business token;
- inscrição no WABA;
- registro do número com PIN de 6 dígitos;
- token e PIN cifrados;
- webhook oficial `GET`/`POST`: challenge, assinatura `X-Hub-Signature-256`, `200` rápido apenas enfileirando o job `whatsapp.inbound` na fila Redis do tenant (dedupe por `phone_number_id:message_id`, `503` se a fila falhar) e worker com RLS/retry/dead-letter;
- janela de atendimento de 24h (`AiConversation.last_inbound_at`): texto livre dentro, template Meta aprovado fora (`meta_template_name`/`meta_template_language`/`meta_template_params` por régua, `SKIPPED` sem template) e `409` para mensagem/aprovação humana fora da janela;
- consentimento/opt-out LGPD: novos clientes com `whatsapp_opt_in=false`, registro de timestamps/origem/versão dos termos no painel, opt-out inbound (`PARAR`, `SAIR`, `STOP`, etc.) pausando automações com auditoria e confirmação;
- crédito de aniversário criado mesmo fora da janela, mas sem envio de texto livre fora dela;
- envio com as credenciais da própria clínica.

A Meta cobra as mensagens na conta de cada clínica. O passo a passo completo,
incluindo sandbox e túnel HTTPS, está em
[`whatsapp-tech-provider.md`](whatsapp-tech-provider.md).

## Agente com Groq

A clínica pode cadastrar a própria chave Groq em `/configuracoes/agente`.
A chave é cifrada, nunca retornada e só o `OWNER` altera. A LLM reescreve
saudações, fallback, preços e link de agendamento e, para dúvidas abertas,
roda o agente PydanticAI com tools de serviços/disponibilidade/link mágico;
links e preços são validados, PII passa pelo `PiiVault` e falhas caem no
fallback determinístico. Guia: [`groq-agent.md`](groq-agent.md).

### 3. Produção

Para atender clientes reais:

- portfólio empresarial e verificação;
- App Review com acesso avançado;
- app em modo Live;
- número dedicado e cartão na conta Meta da clínica;
- templates aprovados para mensagens fora da janela de 24h;
- monitoramento de qualidade e limites.

Checklist objetivo de DNS/TLS, `.env`, bootstrap/Portainer, validação do
webhook e liberação Meta (App Live/Business Verification/App Review) na seção 8
de [`whatsapp-tech-provider.md`](whatsapp-tech-provider.md).

## Como o webhook entra no sistema

```text
WhatsApp/Meta -> POST /api/v1/whatsapp/webhook (X-Hub-Signature-256)
              -> resolve tenant pelo phone_number_id (SECURITY DEFINER)
              -> enfileira whatsapp.inbound em tenant:{id}:queue:default (dedupe)
              -> responde 200 rápido (503 se a fila falhar)
              -> worker consome com RLS e normaliza telefone
              -> MAJOR IA responde com o token da clínica (janela 24h/opt-out)
              -> grava mensagens com RLS e idempotência (external_id)
              -> central /major-ia mostra o histórico
```

O webhook oficial é público, mas só aceita payload com assinatura válida do App
Secret. O endpoint interno antigo (`/api/v1/ai/whatsapp/webhook`) continua
disponível atrás de `X-Internal-Token` para roteadores próprios e simulador.

## Próximo passo recomendado

1. Validar fluxo no simulador mock (sem credenciais).
2. Criar o app Meta/Tech Provider e configurar Embedded Signup v4.
3. Subir um túnel HTTPS e cadastrar o webhook.
4. Conectar o sandbox em `/configuracoes/whatsapp`.
5. Enviar uma mensagem real e validar a resposta da MAJOR IA.
6. Configurar a chave Groq da clínica em `/configuracoes/agente` para habilitar o agente com tools.
7. Só depois conectar número de produção, templates aprovados e gateway real.
8. Para subir produção e liberar o app na Meta, seguir o checklist da seção 8 de
   [`whatsapp-tech-provider.md`](whatsapp-tech-provider.md) (DNS/TLS, `.env`,
   bootstrap/Portainer, webhook, Business Verification/App Review e testes com
   número real).
