"""Configurações centralizadas da API (pydantic-settings)."""

from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.system_step_up import is_strong_runtime_secret

DEFAULT_JWT_SECRET_KEY = "change-me-in-production-at-least-32-bytes"
DEFAULT_ENCRYPTION_KEY = "change-me-encryption-key"
DEFAULT_INTERNAL_API_TOKEN = "dev-internal-token"
DEFAULT_DATABASE_URL = (
    "postgresql+asyncpg://major_app:major_app_dev_only@127.0.0.1:5433/major"
)
DEFAULT_MIGRATION_DATABASE_URL = (
    "postgresql+asyncpg://major:major_dev_only@127.0.0.1:5433/major"
)
DEFAULT_SYSTEM_STEP_UP_SECRET = (
    "major-system-step-up-dev-secret-4f8a2c9d1e7b6a30"
)
DEFAULT_REDIS_URL = "redis://:major_dev_only@127.0.0.1:6380/0"
DEFAULT_STORAGE_ACCESS_KEY_ID = "major_minio"
DEFAULT_STORAGE_SECRET_ACCESS_KEY = "major_minio_dev_only"
DEFAULT_PAYMENT_PROVIDER = "mock"
_PRODUCTION_ENVS = frozenset({"production", "prod"})
_SAFE_DEV_ENVS = frozenset({"development", "dev", "test", "testing", "local"})
_PLACEHOLDER_MARKERS = ("CHANGE_ME", "CHANGEME", "CHANGE-ME")
_DEV_CREDENTIAL_MARKERS = ("DEV_ONLY",)

# `config.py` está em services/api/app/core/config.py.
BASE_DIR = Path(__file__).resolve().parents[2]  # services/api
REPO_ROOT = BASE_DIR.parents[1]  # raiz do monorepo (major/)

# Considera apenas arquivos .env que existem (dev local pode não ter copiado o .env).
_ENV_FILES = tuple(p for p in (REPO_ROOT / ".env", BASE_DIR / ".env") if p.exists())


class Settings(BaseSettings):
    """Configurações carregadas do ambiente e, opcionalmente, do arquivo `.env`."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES or None,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Aplicação
    app_name: str = "Major Studio API"
    app_env: str = "development"
    app_debug: bool = True
    # Cadastro público de novas clínicas (landing/cadastro). Em produção fica
    # desligado por padrão; criação controlada via X-Internal-Token ou flag.
    public_signup_enabled: bool = True
    log_level: str = "DEBUG"
    api_v1_prefix: str = "/api/v1"
    default_tenant_timezone: str = "America/Sao_Paulo"
    public_booking_base_url: str = "http://localhost:3000"
    web_base_url: str = "http://localhost:3000"
    # PWA público (convidado): token de agendamento e sessão de chat
    public_guest_booking_ttl_seconds: int = 7 * 24 * 60 * 60
    public_chat_session_ttl_seconds: int = 24 * 60 * 60
    # Rate limit público (por tenant + IP/token com hash; janela em segundos)
    public_rate_limit_window_seconds: int = 60
    public_rate_limit_max_requests: int = 30
    public_rate_limit_sensitive_max_requests: int = 10
    public_rate_limit_chat_messages_max_requests: int = 30
    internal_api_token: str = DEFAULT_INTERNAL_API_TOKEN
    payment_provider: str = DEFAULT_PAYMENT_PROVIDER
    payment_pix_key: str = "pix@major.local"
    payment_merchant_name: str = "MAJOR STUDIO"
    payment_merchant_city: str = "SAO PAULO"
    payment_subscription_ttl_minutes: int = 30
    # Mercado Pago: credenciais da aplicação (OAuth das clínicas e webhooks)
    # e token da conta do provedor (cobrança recorrente das mensalidades SaaS).
    mercado_pago_api_base_url: str = "https://api.mercadopago.com"
    mercado_pago_auth_base_url: str = "https://auth.mercadopago.com.br/authorization"
    mercado_pago_client_id: str = ""
    mercado_pago_client_secret: str = ""
    mercado_pago_webhook_secret: str = ""
    mercado_pago_platform_access_token: str = ""
    mercado_pago_redirect_uri: str = ""
    mercado_pago_timeout_seconds: float = 15.0
    mercado_pago_token_refresh_margin_seconds: int = 300
    # Feature flag do WhatsApp Tech Provider / Embedded Signup. Quando "false",
    # a aba de conexão Meta some do painel (usar até a aprovação da Meta).
    whatsapp_enabled: bool = True
    whatsapp_provider: str = "mock"
    whatsapp_meta_token: str = ""
    whatsapp_meta_phone_number_id: str = ""
    whatsapp_app_id: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_config_id: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_graph_version: str = "v27.0"
    # Conexão manual de número de teste Meta (homologação); nunca em produção.
    whatsapp_test_number_enabled: bool = False
    groq_base_url: str = "https://api.groq.com/openai/v1"
    # Timeout padrão de chamadas de chat (o antigo 3.5s causava falsos negativos)
    groq_timeout_seconds: float = 20.0
    # Reescrita no WhatsApp: curta para não segurar o webhook
    groq_rewrite_timeout_seconds: float = 8.0
    # Teste de conexão e agente de comandos: mais tolerante a latência
    groq_test_timeout_seconds: float = 30.0
    groq_max_retries: int = 2
    groq_models_cache_seconds: int = 3600
    groq_transcription_model: str = "whisper-large-v3-turbo"
    groq_audio_max_bytes: int = 10 * 1024 * 1024
    # Memória curta da Central de Comando (por usuário + conversa)
    ai_command_history_ttl_seconds: int = 1800
    ai_command_history_max_messages: int = 20
    ai_command_history_recent_messages: int = 10
    ai_command_history_summary_max_chars: int = 700
    # Tempo máximo de uma execução do agente (independente do provedor)
    ai_command_timeout_seconds: float = 45.0
    # Privacidade da MAJOR IA (pseudonimização reversível / PiiVault)
    ai_privacy_enabled: bool = True
    ai_privacy_ttl_seconds: int = 900
    ai_privacy_ner_mode: str = "off"
    # Agente de atendimento do WhatsApp (PydanticAI + tools de leitura/link)
    ai_whatsapp_agent_enabled: bool = True
    ai_whatsapp_agent_timeout_seconds: float = 8.0

    # Infraestrutura (portas do HOST do compose de dev; ver .env.example)
    database_url: str = DEFAULT_DATABASE_URL
    migration_database_url: str = DEFAULT_MIGRATION_DATABASE_URL
    redis_url: str = DEFAULT_REDIS_URL

    # Segurança / Autenticação
    jwt_secret_key: str = DEFAULT_JWT_SECRET_KEY
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 15
    jwt_refresh_token_expire_days: int = 7
    jwt_refresh_reuse_grace_seconds: int = 30
    jwt_issuer: str = "major-api"
    jwt_audience: str = "major-clients"
    system_admin_password: str = ""
    # Segredo HMAC dos tokens step-up de uso único (mutações do console master).
    system_step_up_secret: str = DEFAULT_SYSTEM_STEP_UP_SECRET
    # Limites de autenticação (força bruta / abuso de endpoints públicos)
    auth_rate_limit_window_seconds: int = 15 * 60
    auth_login_max_attempts: int = 10
    auth_login_ip_max_attempts: int = 10
    auth_refresh_ip_max_requests: int = 20
    auth_forgot_password_max_requests: int = 5
    auth_forgot_password_ip_max_requests: int = 10
    auth_password_reset_max_attempts: int = 10
    # Proxies reversos confiáveis (lista separada por vírgula de IPs/CIDRs).
    # Vazio = fail-closed: X-Forwarded-For não é confiado.
    trusted_proxies: str = ""
    # Limite padrão de corpo HTTP da API (upload de anexos e transcrição têm
    # limites próprios e maiores).
    max_request_body_bytes: int = 1024 * 1024

    # Storage privado (local assinado em dev; S3/MinIO/R2 em produção)
    storage_provider: str = "local"
    storage_bucket: str = "major-private"
    storage_region: str = "us-east-1"
    storage_endpoint: str | None = "http://127.0.0.1:9000"
    # Endpoint público usado SOMENTE para gerar URLs pré-assinadas (celular/web).
    # Vazio = usa storage_endpoint. Em produção self-hosted: https://storage.<dominio>.
    storage_public_endpoint: str = ""
    storage_access_key_id: str = DEFAULT_STORAGE_ACCESS_KEY_ID
    storage_secret_access_key: str = DEFAULT_STORAGE_SECRET_ACCESS_KEY
    storage_presigned_url_ttl_seconds: int = 60
    storage_local_path: str = "var/storage-private"
    storage_max_attachment_bytes: int = 10 * 1024 * 1024
    encryption_key: str = DEFAULT_ENCRYPTION_KEY

    # E-mail transacional (mock em dev; SMTP em produção)
    email_provider: str = "mock"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = "noreply@major.localhost"

    # Workers agendados / fila assíncrona
    scheduler_interval_seconds: int = 300
    scheduler_run_once: bool = False
    scheduler_run_on_start: bool = True
    scheduler_lock_ttl_seconds: int = 900
    scheduler_jobs: str = "birthday_credits,automations,billing_access"
    worker_queue_name: str = "default"
    queue_poll_interval_seconds: float = 5.0
    queue_batch_size: int = 10
    queue_lock_ttl_seconds: int = 60
    queue_max_attempts: int = 3
    queue_dedupe_ttl_seconds: int = 86400
    queue_dead_letter_ttl_seconds: int = 604800
    queue_run_once: bool = False

    @model_validator(mode="after")
    def _reject_insecure_production_secrets(self) -> "Settings":
        """Falha fechada em produção com segredos/credenciais default."""
        if self.app_env.strip().lower() not in _PRODUCTION_ENVS:
            return self

        def _has_placeholder(upper: str) -> bool:
            return any(marker in upper for marker in _PLACEHOLDER_MARKERS)

        def _insecure(value: str, *, minimum: int, default: str) -> bool:
            normalized = value.strip()
            upper = normalized.upper()
            return (
                not normalized
                or len(normalized) < minimum
                or normalized == default
                or _has_placeholder(upper)
            )

        def _insecure_url(value: str, *, default: str) -> bool:
            normalized = value.strip()
            if not normalized or normalized == default:
                return True
            upper = normalized.upper()
            if _has_placeholder(upper):
                return True
            return any(
                marker in upper for marker in _DEV_CREDENTIAL_MARKERS
            )

        def _insecure_credential(value: str, *, default: str) -> bool:
            normalized = value.strip()
            if not normalized or normalized == default:
                return True
            upper = normalized.upper()
            if _has_placeholder(upper):
                return True
            return any(
                marker in upper for marker in _DEV_CREDENTIAL_MARKERS
            )

        invalid: list[str] = []
        if _insecure(
            self.jwt_secret_key,
            minimum=32,
            default=DEFAULT_JWT_SECRET_KEY,
        ):
            invalid.append("JWT_SECRET_KEY")
        if _insecure(
            self.encryption_key,
            minimum=32,
            default=DEFAULT_ENCRYPTION_KEY,
        ):
            invalid.append("ENCRYPTION_KEY")
        if _insecure(
            self.internal_api_token,
            minimum=16,
            default=DEFAULT_INTERNAL_API_TOKEN,
        ):
            invalid.append("INTERNAL_API_TOKEN")
        # SYSTEM_STEP_UP_SECRET é validado apenas no startup da API (não aqui):
        # worker, scheduler e o one-off `migrate` instanciam Settings em
        # produção sem receber esse segredo.
        if _insecure_url(self.database_url, default=DEFAULT_DATABASE_URL):
            invalid.append("DATABASE_URL")
        if _insecure_url(self.redis_url, default=DEFAULT_REDIS_URL):
            invalid.append("REDIS_URL")
        if self.storage_provider.strip().lower() != "local":
            if _insecure_credential(
                self.storage_access_key_id,
                default=DEFAULT_STORAGE_ACCESS_KEY_ID,
            ):
                invalid.append("STORAGE_ACCESS_KEY_ID")
            if _insecure_credential(
                self.storage_secret_access_key,
                default=DEFAULT_STORAGE_SECRET_ACCESS_KEY,
            ):
                invalid.append("STORAGE_SECRET_ACCESS_KEY")
        if self.payment_provider.strip().lower() in {"", "mock"}:
            invalid.append("PAYMENT_PROVIDER")
        if self.payment_provider.strip().lower() == "mercadopago":
            for name, value in (
                ("MERCADO_PAGO_CLIENT_ID", self.mercado_pago_client_id),
                ("MERCADO_PAGO_CLIENT_SECRET", self.mercado_pago_client_secret),
                ("MERCADO_PAGO_WEBHOOK_SECRET", self.mercado_pago_webhook_secret),
                (
                    "MERCADO_PAGO_PLATFORM_ACCESS_TOKEN",
                    self.mercado_pago_platform_access_token,
                ),
            ):
                if _insecure_credential(value, default=""):
                    invalid.append(name)
        if invalid:
            raise ValueError(
                "Configuração insegura em produção; defina valores fortes para: "
                + ", ".join(invalid)
            )
        return self


def is_system_step_up_secret_acceptable(
    *,
    secret: str,
    app_env: str,
) -> bool:
    """Valida o segredo HMAC do step-up sem expor o valor.

    O valor default do repositório só é aceito em development/test/local; em
    produção, homologação ou staging exige segredo próprio forte.
    """
    if not is_strong_runtime_secret(secret):
        return False
    if app_env.strip().lower() in _SAFE_DEV_ENVS:
        return True
    return secret.strip() != DEFAULT_SYSTEM_STEP_UP_SECRET


def validate_api_production_step_up_secret(
    *,
    secret: str,
    app_env: str,
) -> None:
    """Fail-fast da API em produção para o segredo do step-up.

    Fica fora de ``Settings`` porque worker, scheduler e o serviço one-off
    ``migrate`` também instanciam ``Settings`` e, por desenho, não recebem
    ``SYSTEM_STEP_UP_SECRET``.
    """
    if app_env.strip().lower() not in _PRODUCTION_ENVS:
        return
    if not is_system_step_up_secret_acceptable(
        secret=secret,
        app_env=app_env,
    ):
        raise ValueError(
            "Configuração insegura em produção; defina valor forte para: "
            "SYSTEM_STEP_UP_SECRET"
        )


@lru_cache
def get_settings() -> Settings:
    """Retorna a instância única (cacheada) das configurações."""
    return Settings()


settings = get_settings()
