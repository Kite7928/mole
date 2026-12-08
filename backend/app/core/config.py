"""Runtime configuration helpers."""

from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _default_database_url() -> str:
    return f"sqlite+aiosqlite:///{(BACKEND_ROOT / 'app.db').as_posix()}"


def _default_upload_dir() -> str:
    return (BACKEND_ROOT / "uploads").as_posix()


def _default_redis_url() -> str:
    return "redis://localhost:6379/0"


class Settings(BaseSettings):
    APP_NAME: str = "AI公众号写作助手"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    TRUST_PROXY_HEADERS: bool = False
    ADMIN_USERNAME: Optional[str] = None
    ADMIN_INITIAL_PASSWORD: Optional[str] = None
    ADMIN_SESSION_SECRET: Optional[str] = None
    CREDENTIAL_ENCRYPTION_SECRET: Optional[str] = None
    ADMIN_SESSION_TTL_HOURS: int = 24
    ADMIN_LOGIN_MAX_FAILURES: int = 5
    ADMIN_LOGIN_LOCK_SECONDS: int = 300
    ADMIN_SESSION_SECURE: bool = True
    LOCAL_DEV_DB_BOOTSTRAP: bool = False
    DATABASE_URL: str = _default_database_url()
    REDIS_URL: str = _default_redis_url()
    OPENAI_API_KEY: Optional[str] = None
    # OpenAI 兼容协议默认：官方或三方中转站均可。中转站改 OPENAI_BASE_URL + 模型名即可。
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-5-nano"
    OPENAI_MAX_OUTPUT_TOKENS: int = 8000
    DEEPSEEK_API_KEY: Optional[str] = None
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com/v1"
    DEEPSEEK_MODEL: str = "deepseek-chat"
    GEMINI_API_KEY: Optional[str] = None
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    GEMINI_MODEL: str = "gemini-pro"
    ZHIPU_API_KEY: Optional[str] = None
    CLAUDE_API_KEY: Optional[str] = None
    QWEN_API_KEY: Optional[str] = None
    MOONSHOT_API_KEY: Optional[str] = None
    STEPFUN_API_KEY: Optional[str] = None
    STEPFUN_BASE_URL: str = "https://api.stepfun.com/v1"
    STEPFUN_MODEL: str = "step-2-mini"
    PEXELS_API_KEY: Optional[str] = None
    LEONARDO_API_KEY: Optional[str] = None
    ZHIPU_BASE_URL: str = "https://open.bigmodel.cn/api/paas/v4"
    ZHIPU_MODEL: str = "glm-4-flash"
    WECHAT_APP_ID: Optional[str] = None
    WECHAT_APP_SECRET: Optional[str] = None
    WECHAT_TOKEN_CACHE_TTL: int = 7200
    RSSHUB_BASE_URL: str = "https://rsshub.app"
    # 兜底 RSSHub 实例(逗号分隔)。主实例不可用时按序回退。
    # 不要把未启动的 localhost:1200 配成唯一主源，否则热点 cron 会空转超时。
    RSSHUB_FALLBACK_URLS: list[str] = Field(
        default_factory=lambda: [
            "https://rsshub.rssforever.com",
            "https://rsshub.pseudoyu.com",
        ]
    )
    UPLOAD_DIR: str = _default_upload_dir()
    # 对外媒体基址；留空时返回同源相对路径 /uploads/...
    PUBLIC_BASE_URL: str = ""
    TEMP_DIR: str = "temp"
    MAX_UPLOAD_SIZE: int = 20 * 1024 * 1024
    # SQLite 本地模式下，Redis 不可用时由 API 进程内定时抓取热点。
    # 仅适用于单进程部署；生产多 worker 仍应使用 ARQ Worker。
    INPROCESS_CRON_ENABLED: bool = True
    INPROCESS_CRON_INTERVAL_SECONDS: int = 600
    LOG_LEVEL: str = "INFO"
    LOG_FILE: str = "logs/app.log"
    LOG_MAX_BYTES: int = 10 * 1024 * 1024
    LOG_BACKUP_COUNT: int = 5
    PUBLISH_COMPLIANCE_GATE_ENABLED: bool = True
    PUBLISH_DECLARED_QUALIFICATIONS: list[str] = []
    WECHAT_DRAFT_WRITES_ENABLED: bool = False
    LEGACY_PLATFORM_PUBLISH_ENABLED: bool = False
    LEGACY_STATS_SYNC_ENABLED: bool = False
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 30
    DB_POOL_RECYCLE: int = 3600
    DB_POOL_PRE_PING: bool = True
    COGVIEW_API_KEY: Optional[str] = None
    COGVIEW_BASE_URL: str = "https://open.bigmodel.cn/api/paas/v4/images/generations"
    COGVIEW_MODEL: str = "cogview-3-flash"
    DALL_E_API_KEY: Optional[str] = None
    DALL_E_BASE_URL: str = "https://api.openai.com/v1"
    DALL_E_MODEL: str = "dall-e-3"
    DALL_E_SIZE: str = "1024x1024"
    DALL_E_QUALITY: str = "standard"
    MIDJOURNEY_API_KEY: Optional[str] = None
    MIDJOURNEY_BASE_URL: str = "https://api.midjourney.com/v1"
    STABLE_DIFFUSION_API_KEY: Optional[str] = None
    STABLE_DIFFUSION_BASE_URL: str = "https://api.stability.ai/v1"
    STABLE_DIFFUSION_MODEL: str = "stable-diffusion-xl-1024-v1-0"
    TONGYI_WANXIANG_API_KEY: Optional[str] = None
    METRICS_SYNC_API_URL: Optional[str] = None
    METRICS_SYNC_API_KEY: Optional[str] = None
    METRICS_SYNC_TIMEOUT_SECONDS: int = 15
    RSS_FETCH_RETRIES: int = 2
    RSS_FETCH_RETRY_DELAY: float = 0.8
    RSS_FETCH_TRUST_ENV: bool = False
    # 仅外网热点源（Reddit/Bluesky/X）使用；国内源仍直连，避免坏代理拖垮全源
    HOTSPOT_EXTERNAL_PROXY: Optional[str] = None
    # Reddit 子版列表；默认科技向
    HOTSPOT_REDDIT_SUBREDDITS: list[str] = Field(
        default_factory=lambda: [
            "technology",
            "MachineLearning",
            "programming",
            "artificial",
            "LocalLLaMA",
        ]
    )
    # X/Twitter 账号列表（经 Nitter RSS）
    HOTSPOT_X_ACCOUNTS: list[str] = Field(
        default_factory=lambda: [
            "OpenAI",
            "AnthropicAI",
            "GoogleDeepMind",
            "huggingface",
            "PyTorch",
        ]
    )
    # Nitter 实例，按优先级
    HOTSPOT_NITTER_BASE_URLS: list[str] = Field(
        default_factory=lambda: ["https://nitter.net"]
    )
    # 搜索需求源（search_suggest）种子词：360/Bing 联想词按种子展开，
    # 捕捉真实搜索长尾需求（5118 的原始料），供「今日可写」与标题评分需求维度共用
    HOTSPOT_SEARCH_SEEDS: list[str] = Field(
        default_factory=lambda: [
            "公众号写作",
            "AI工具",
            "非遗",
            "副业",
            "传统文化",
        ]
    )

    @field_validator(
        "CORS_ORIGINS",
        "RSSHUB_FALLBACK_URLS",
        "HOTSPOT_REDDIT_SUBREDDITS",
        "HOTSPOT_X_ACCOUNTS",
        "HOTSPOT_NITTER_BASE_URLS",
        "HOTSPOT_SEARCH_SEEDS",
        mode="before",
    )
    @classmethod
    def parse_cors_origins(cls, value):
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return []
            # 允许 JSON 数组或逗号分隔
            if text.startswith("["):
                import json

                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, list):
                        return [str(item).strip() for item in parsed if str(item).strip()]
                except json.JSONDecodeError:
                    pass
            return [item.strip() for item in text.split(",") if item.strip()]
        return value

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, value):
        if isinstance(value, str) and value.startswith("sqlite") and ":///" in value:
            schema, path = value.split(":///", 1)
            if path and path != ":memory:" and not Path(path).is_absolute():
                return f"{schema}:///{(PROJECT_ROOT / path).resolve().as_posix()}"
        return value

    @field_validator("UPLOAD_DIR", mode="before")
    @classmethod
    def normalize_upload_dir(cls, value):
        path = Path(value or _default_upload_dir())
        return (path if path.is_absolute() else (PROJECT_ROOT / path).resolve()).as_posix()

    @field_validator("HOTSPOT_EXTERNAL_PROXY", mode="before")
    @classmethod
    def normalize_hotspot_external_proxy(cls, value):
        # httpx 0.26 只接受 socks5；socks5 由代理解析域名，语义与 socks5h 一致。
        if isinstance(value, str):
            text = value.strip()
            if text.lower().startswith("socks5h://"):
                return "socks5://" + text[len("socks5h://"):]
        return value

    class Config:
        env_file = [str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")]
        case_sensitive = True
        extra = "allow"


settings = Settings()

_AI_PROVIDER_ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "zhipu": "ZHIPU_API_KEY",
    "claude": "CLAUDE_API_KEY",
    "qwen": "QWEN_API_KEY",
    "moonshot": "MOONSHOT_API_KEY",
    "stepfun": "STEPFUN_API_KEY",
}


def get_ai_provider_api_key(provider: str) -> Optional[str]:
    env_key = _AI_PROVIDER_ENV_KEYS.get(provider.lower())
    return getattr(settings, env_key, None) if env_key else None


def set_ai_provider_api_key(provider: str, api_key: str | None) -> None:
    env_key = _AI_PROVIDER_ENV_KEYS.get(provider.lower())
    if env_key:
        setattr(settings, env_key, api_key)


def get_ai_provider_names() -> tuple[str, ...]:
    return tuple(_AI_PROVIDER_ENV_KEYS)


def validate_admin_auth_settings() -> None:
    if settings.DEBUG:
        return
    if any(not getattr(settings, name) for name in ("ADMIN_USERNAME", "ADMIN_INITIAL_PASSWORD", "ADMIN_SESSION_SECRET")):
        raise RuntimeError("生产环境缺少管理员认证配置")


def validate_runtime_security_settings() -> None:
    validate_admin_auth_settings()
    if settings.DEBUG:
        return
    if not settings.ADMIN_SESSION_SECURE:
        raise RuntimeError("生产环境必须启用 HTTPS 安全会话 Cookie")
    for flag_name in (
        "WECHAT_DRAFT_WRITES_ENABLED",
        "LEGACY_PLATFORM_PUBLISH_ENABLED",
        "LEGACY_STATS_SYNC_ENABLED",
    ):
        if getattr(settings, flag_name):
            raise RuntimeError(f"生产环境禁止启用 {flag_name}")
