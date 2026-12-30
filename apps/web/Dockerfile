# syntax=docker/dockerfile:1

# Imagem de produção do painel Web (Next.js 15).
# Contexto de build: raiz do monorepo (`docker build -f apps/web/Dockerfile .`).
# Por isso os COPY referenciam apenas arquivos de apps/web explicitamente,
# evitando copiar .env, node_modules, .next, testes ou outros apps.

FROM node:20-bookworm-slim@sha256:2cf067cfed83d5ea958367df9f966191a942351a2df77d6f0193e162b5febfc0 AS base

ENV NEXT_TELEMETRY_DISABLED=1

RUN npm install -g pnpm@9.15.9 --no-audit --no-fund \
    && npm cache clean --force

WORKDIR /app

FROM base AS deps

COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile

FROM base AS builder

# Rewrites do Next são resolvidos no build: a API precisa ser o hostname interno
# da rede Docker do compose de produção.
ARG API_PROXY_TARGET=http://api:8000
ENV API_PROXY_TARGET=${API_PROXY_TARGET} \
    NODE_ENV=production

COPY --from=deps /app/node_modules ./node_modules
COPY apps/web/package.json apps/web/pnpm-lock.yaml apps/web/next.config.ts \
     apps/web/tsconfig.json apps/web/next-env.d.ts apps/web/.eslintrc.json ./
COPY apps/web/app ./app
COPY apps/web/components ./components
COPY apps/web/lib ./lib
COPY apps/web/public ./public

RUN pnpm build \
    && mkdir -p /app/typescript-runtime \
    && cp -RL /app/node_modules/typescript/. /app/typescript-runtime/

FROM builder AS build-artifacts

# Cache de build do Next não é necessário em runtime.
RUN rm -rf /app/.next/cache

FROM base AS prod-deps

COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --prod --frozen-lockfile

FROM base AS runner

ARG API_PROXY_TARGET=http://api:8000
ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    API_PROXY_TARGET=${API_PROXY_TARGET}

COPY --from=prod-deps --chown=node:node /app/node_modules ./node_modules

# Next 15 carrega next.config.ts no `next start` e exige o pacote typescript
# em runtime; como ele é devDependency, copiamos apenas esse pacote.
RUN rm -rf ./node_modules/typescript
COPY --from=build-artifacts --chown=node:node /app/typescript-runtime ./node_modules/typescript

COPY --from=build-artifacts --chown=node:node /app/.next ./.next
COPY --from=build-artifacts --chown=node:node /app/public ./public
COPY --from=build-artifacts --chown=node:node /app/package.json ./package.json
COPY --from=build-artifacts --chown=node:node /app/pnpm-lock.yaml ./pnpm-lock.yaml
COPY --from=build-artifacts --chown=node:node /app/next.config.ts ./next.config.ts
COPY --from=build-artifacts --chown=node:node /app/tsconfig.json ./tsconfig.json

USER node

EXPOSE 3000

CMD ["pnpm", "start"]
