# Integração Mercado Pago

Integração multi-tenant para:

1. **Clínica recebendo dos próprios clientes** — a clínica conecta a conta
   Mercado Pago dela (OAuth ou access token) e passa a gerar:
   - Pix avulso de sinal de agendamento e de cobrança avulsa;
   - assinaturas recorrentes dos planos (`preapproval`) com checkout Mercado Pago
     (cartão e meios habilitados na conta, incluindo Pix quando disponível).
2. **Provedor cobrando as clínicas** — o dono do Major Studio configura a conta
   Mercado Pago do provedor e gera, no console `/sistema`:
   - Pix avulso da mensalidade SaaS;
   - link de assinatura recorrente da mensalidade (checkout Mercado Pago).
     A confirmação de pagamento atualiza `tenant_payments` e `paid_until`
     automaticamente via webhook (ou conciliação por polling).

> **Pix Automático:** o Mercado Pago não documenta uma API pública separada de
> Pix Automático. O fluxo implementado usa `preapproval` com `status: pending`
> e `init_point`, que é o checkout de assinatura do Mercado Pago; os meios
> oferecidos ao pagador dependem do que está habilitado na conta. O Pix avulso
> usa a Payments API (`/v1/payments`, `payment_method_id: pix`).

## 1. Credenciais da aplicação (ambiente)

Cadastre a aplicação em <https://www.mercadopago.com.br/developers/panel/app> e
defina:

```bash
PAYMENT_PROVIDER=mercadopago

MERCADO_PAGO_CLIENT_ID=...
MERCADO_PAGO_CLIENT_SECRET=...
MERCADO_PAGO_WEBHOOK_SECRET=...
# Access token da conta do provedor (usado para cobrar as clínicas)
MERCADO_PAGO_PLATFORM_ACCESS_TOKEN=APP_USR-...

# Opcional: por padrão deriva de PUBLIC_BOOKING_BASE_URL
# MERCADO_PAGO_REDIRECT_URI=https://seu-dominio/api/v1/payments/mercadopago/oauth/callback
```

No painel do Mercado Pago, configure:

- **Redirect URL OAuth:** `https://<dominio>/api/v1/payments/mercadopago/oauth/callback`
- **Webhook URL:** `https://<dominio>/api/v1/payments/mercadopago/webhook`
- **Eventos:** `payment`, `subscription_preapproval`,
  `subscription_authorized_payment` (e `mp-connect` se usar OAuth).

O webhook valida `x-signature` (`HMAC-SHA256` no manifest
`id:<data.id>;request-id:<x-request-id>;ts:<ts>;`). Sem segredo/assinatura
válida a API responde `401`. Em produção, a aplicação exige as credenciais
`MERCADO_PAGO_*` quando `PAYMENT_PROVIDER=mercadopago`.

## 2. Clínica conectando a conta

- Em **Pagamentos** (`/pagamentos`), o `OWNER` vê o cartão **Mercado Pago**:
  - **Conectar Mercado Pago** → fluxo OAuth (redireciona para o Mercado Pago e
    volta para `/pagamentos?mercadopago=connected`);
  - **Conectar com access token (avançado)** → conexão manual (útil para testes
    ou contas com token próprio, com assinatura secreta de webhook opcional).
- Tokens são cifrados com `ENCRYPTION_KEY` no banco e nunca retornados pela API.
- Cada conta Mercado Pago só pode estar conectada em uma clínica.
- Desconectar apaga as credenciais locais e impede novas cobranças; assinaturas
  já criadas no Mercado Pago devem ser pausadas/canceladas no painel do
  Mercado Pago (ou via API `PUT /preapproval/{id}`).
- Sem conta conectada:
  - em desenvolvimento (`PAYMENT_PROVIDER=mock`), o Pix continua usando o BR
    Code mock;
  - fora de `mock`, a geração de Pix falha com erro controlado pedindo conexão.

## 3. Clínica cobrando os próprios clientes

- **Sinal de agendamento / cobrança Pix:** `create_payment_intent` usa a conta
  conectada da clínica (`POST /v1/payments`, `payment_method_id=pix`,
  `external_reference` = id do `PaymentIntent`, `X-Idempotency-Key`).
  - O QR Code e o copia-e-cola vêm do Mercado Pago; o polling público
    (`GET /api/v1/public/{slug}/payments/{id}`) e o webhook confirmam o
    pagamento (`confirm_payment`) e liberam agendamento/assinatura.
- **Assinatura recorrente de plano:** no link público, quando a clínica tem
  Mercado Pago conectado, o cliente escolhe **Cartão ou Pix automático**
  (`payment_mode: recurring`). A API cria um `preapproval` pendente na conta da
  clínica e devolve `checkout_url`; o cliente informa o e-mail e finaliza no
  checkout. Webhooks de `subscription_authorized_payment` ativam/renovam o ciclo
  (`current_period_start/end`) e registram o `PaymentIntent` conciliado.

## 4. Provedor cobrando as clínicas (`/sistema`)

No console master, expanda **Mercado Pago** no cartão da clínica:

- **Gerar Pix da mensalidade** → `POST /system/billing/tenants/{id}/mercadopago/pix`
  (exige step-up `tenant.payment`); retorna QR/copia-e-cola; o pagamento
  aprovado cria `tenant_payments` (`provider=mercadopago`, `external_id` do
  pagamento) e avança `tenant_billing.paid_until`.
- **Gerar assinatura recorrente** → informe o e-mail do pagador; retorna o link
  de checkout. Cobranças recorrentes aprovadas também registram `tenant_payments`
  e avançam o período, de forma idempotente.

## 5. Endpoints principais

| Método | Caminho | Descrição |
| :--- | :--- | :--- |
| `GET` | `/api/v1/payments/mercadopago/connection` | Estado da conexão (gestor) |
| `GET` | `/api/v1/payments/mercadopago/oauth/url` | URL OAuth (owner) |
| `GET` | `/api/v1/payments/mercadopago/oauth/callback` | Callback OAuth |
| `POST` | `/api/v1/payments/mercadopago/connect-token` | Conexão manual (owner) |
| `DELETE` | `/api/v1/payments/mercadopago/connection` | Desconectar (owner) |
| `POST` | `/api/v1/payments/mercadopago/webhook` | Webhook (assinado) |
| `GET` | `/api/v1/system/billing/mercadopago/status` | Status no console master |
| `POST` | `/api/v1/system/billing/tenants/{id}/mercadopago/pix` | Pix SaaS (step-up) |
| `GET` | `/api/v1/system/billing/tenants/{id}/mercadopago/charges/{charge_id}` | Consulta/concilião |
| `POST` | `/api/v1/system/billing/tenants/{id}/mercadopago/preapproval` | Assinatura SaaS (step-up) |

## 6. Tabelas novas (migration `0058_mercadopago_integration`)

- `tenant_payment_accounts` — conta Mercado Pago por clínica (tokens cifrados,
  `mp_user_id` único, RLS por tenant).
- `payment_preapprovals` — assinaturas recorrentes (plano de cliente ou
  mensalidade SaaS), com `scope`, `reference_id`, `external_id` e checkout.
- `platform_payment_charges` — cobranças Pix avulsas da mensalidade SaaS.
- `payment_intents.external_id` — id do pagamento no gateway (idempotência).
- `tenant_payments.provider` / `external_id` — origem e idempotência de
  pagamentos SaaS sincronizados.

Funções `SECURITY DEFINER` restritas (retornam só `tenant_id`) para o webhook
resolver a clínica sem JWT: `resolve_tenant_id_by_mercadopago_user`,
`resolve_tenant_id_by_mercadopago_preapproval` e
`resolve_tenant_id_by_platform_charge`.

## 7. Testes

```bash
cd services/api
uv run pytest -q tests/test_mercadopago.py tests/integration/test_mercadopago.py
```

Cobrem: validação HMAC, payloads sem float, OAuth/conexão manual, conflito de
conta entre tenants, RBAC, Pix de sinal com webhook/polling, billing SaaS
(Pix + assinatura recorrente) e assinatura recorrente de plano de cliente.
