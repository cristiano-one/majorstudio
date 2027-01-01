# Major Studio — App Mobile (Expo)

App nativo iOS/Android para colaboradores, administradores e donos da clínica.

## O que tem

- login com JWT + refresh token salvo no **SecureStore**;
- **MAJOR IA** com comandos por texto e dois modos de voz:
  - **ditado**: o microfone no campo converte fala em texto, mas não envia;
  - **conversa por voz**: ligação em tempo real com detecção de silêncio,
    resposta falada e interrupção quando a pessoa fala por cima.
- **Agenda** do dia com navegação de data, confirmação, conclusão e
  cancelamento;
- **Início** com resumo do dia, check-ins, comissão, próximos atendimentos e
  atalhos para agenda, clientes e perfil;
- **Agenda** com confirmação, conclusão, cancelamento e status de check-in;
- **Clientes** com busca, telefone mascarado para colaborador, avaliação
  pós-atendimento (+5/−10 no score) e **prontuário**;
- **Prontuário**: evoluções clínicas, consentimento LGPD, fotos pela câmera ou
  galeria, upload privado via pre-signed URL de 60s e exclusão de anexos por
  gestores;
- **Equipe** (gestor/admin) com papéis e comissões;
- **Perfil** com comissão do próprio usuário e logout;
- tema primário da clínica aplicado ao app para gestores.

## Rodar

```bash
cd apps/mobile
pnpm install
pnpm start
```

A API padrão é:

- iOS Simulator: `http://127.0.0.1:8010`
- Android Emulator: `http://10.0.2.2:8010`

Para aparelho físico, use o IP da máquina (ou a URL HTTPS de produção):

```bash
cp .env.example .env   # ajuste EXPO_PUBLIC_API_URL
pnpm start
# ou pontual:
EXPO_PUBLIC_API_URL=http://192.168.0.10:8010 pnpm start
```

`EXPO_PUBLIC_API_URL` é embutida no bundle em tempo de build: em aparelho
físico/produção use `https://api.<seu-domínio>` (HTTPS obrigatório para builds
de produção) e **regenere o build** se o domínio mudar. O servidor Oracle
hospeda a API, o painel web/PWA e o storage (`storage.<domínio>`), não o
binário nativo — o app é instalado no aparelho.

O usuário demo (`demo@example.com`) é criado pelo seed de desenvolvimento; a
senha fica apenas no seed local e **não** é pré-preenchida na tela de login.

## Qualidade

```bash
pnpm lint
pnpm tsc --noEmit
pnpm test
```

> O build nativo (`expo prebuild`/EAS) roda fora deste ambiente; a validação
> aqui é TypeScript + testes + lint.

## Build EAS e distribuição

O perfil está em `eas.json` (preview interno e production). Requer login e
credenciais da Apple/Google; o projeto EAS (`extra.eas.projectId`) é criado no
primeiro `eas build`/`eas init`.

Antes do build de homologação/produção, defina `EXPO_PUBLIC_API_URL` no perfil
do EAS (`eas.json` → `build.preview.env` / `build.production.env`) ou nas
variáveis de ambiente do projeto EAS:

```json
{
  "build": {
    "preview": {
      "distribution": "internal",
      "env": { "EXPO_PUBLIC_API_URL": "https://api.seu-dominio.com.br" }
    },
    "production": {
      "autoIncrement": true,
      "env": { "EXPO_PUBLIC_API_URL": "https://api.seu-dominio.com.br" }
    }
  }
}
```

```bash
npx eas-cli login
npx eas-cli build --profile preview --platform android   # APK interno p/ teste
npx eas-cli build --profile production --platform android
npx eas-cli build --profile production --platform ios
```

> O perfil `preview` já gera APK Android apontando para a API de homologação
> (`https://api.hml-dev.majorstudio.com.br`). Para produção, configure
> `EXPO_PUBLIC_API_URL` do perfil `production` com o domínio de produção.

- **Android:** o build `preview` gera APK de distribuição interna; para clientes
  em geral publique na Play Store ou hospede o APK na landing do próprio
  servidor (download direto).
- **iOS:** requer conta Apple Developer; teste via TestFlight ou publicação na
  App Store (não é possível “hospedar” o IPA no VPS para instalação direta).
- **Validação rápida sem loja:** use Expo Go apontando para uma API acessível
  pelo celular (LAN ou HTTPS público).
- O servidor precisa de DNS/HTTPS válidos em `api.<domínio>` (API) e
  `storage.<domínio>` (URLs pré-assinadas de anexos no prontuário). O painel
  web/PWA em `app.<domínio>` funciona no celular sem build nativo.
- Push notifications ainda não estão implementadas no app (dependem de
  `expo-notifications`/credenciais EAS); login, agenda, clientes, prontuário,
  financeiro etc. funcionam sem push.
- Se mudar o domínio, gere novos builds com o novo `EXPO_PUBLIC_API_URL`.
