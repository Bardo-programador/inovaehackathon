"""Configuração lida de variáveis de ambiente (ou de um arquivo .env)."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent


def _load_dotenv(path: Path) -> None:
    """Carrega um .env simples (CHAVE=valor) sem dependência extra."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(PROJECT_DIR / ".env")


IS_VERCEL = bool(os.getenv("VERCEL"))


def _flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, "1" if default else "0").lower() in {"1", "true", "yes", "sim"}


@dataclass(frozen=True)
class Settings:
    # LLM via OpenRouter (API compatível com OpenAI; troca de modelo só pelo .env).
    openrouter_api_key: str | None = field(default_factory=lambda: os.getenv("OPENROUTER_API_KEY"))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "anthropic/claude-haiku-5.5"))
    # Modelos tentados pelo OpenRouter se o principal falhar (separados por vírgula).
    llm_fallback_models: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            m.strip()
            for m in os.getenv("LLM_FALLBACK_MODELS", "google/gemini-2.5-flash").split(",")
            if m.strip()
        )
    )
    llm_reasoning_effort: str = field(default_factory=lambda: os.getenv("LLM_REASONING_EFFORT", "low"))
    openrouter_url: str = field(
        default_factory=lambda: os.getenv(
            "OPENROUTER_URL", "https://openrouter.ai/api/v1/chat/completions"
        )
    )
    groq_api_key: str | None = field(default_factory=lambda: os.getenv("GROQ_API_KEY"))
    groq_stt_model: str = field(
        default_factory=lambda: os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo")
    )
    google_factcheck_key: str | None = field(
        default_factory=lambda: os.getenv("GOOGLE_FACTCHECK_API_KEY")
    )
    tts_voice: str = field(default_factory=lambda: os.getenv("TTS_VOICE", "pt-BR-FranciscaNeural"))
    tts_enabled: bool = field(default_factory=lambda: _flag("TTS_ENABLED", True))
    # Modo demo: reaproveita respostas já calculadas (cache) antes de chamar APIs.
    demo_mode: bool = field(default_factory=lambda: _flag("DEMO_MODE", False))
    # Na Vercel só /tmp é gravável (e é temporário: radar e cache somem entre instâncias).
    data_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv("DATA_DIR", "/tmp/confere" if IS_VERCEL else str(PROJECT_DIR / "var"))
        )
    )
    # A Vercel recusa requisições acima de 4,5 MB, então lá o limite padrão é 4 MB.
    max_upload_mb: int = field(
        default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "4" if IS_VERCEL else "15"))
    )
    # Assina as URLs de áudio (/fala) para o endpoint não virar um TTS aberto.
    app_secret: str = field(
        default_factory=lambda: os.getenv("APP_SECRET") or secrets.token_hex(32)
    )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "confere.sqlite3"

    @property
    def audio_dir(self) -> Path:
        return self.data_dir / "audio"

    @property
    def has_llm(self) -> bool:
        return bool(self.openrouter_api_key)


settings = Settings()
