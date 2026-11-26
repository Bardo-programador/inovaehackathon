"""Texto → fala com edge-tts (vozes neurais gratuitas em pt-BR).

O áudio é gerado sob demanda, quando a pessoa aperta "Ouvir": a resposta escrita não
espera o TTS. A URL (/fala?t=...&s=...) carrega o texto e uma assinatura HMAC, então
funciona em servidores sem estado (Vercel) e pode ficar em cache na CDN.
Se falhar (sem internet, por exemplo), a página usa a voz do próprio navegador.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
from urllib.parse import urlencode

from app.config import settings

log = logging.getLogger(__name__)

MAX_TEXT_CHARS = 1500


def sign(text: str) -> str:
    return hmac.new(settings.app_secret.encode(), text.encode(), hashlib.sha256).hexdigest()[:32]


def verify(text: str, signature: str) -> bool:
    return hmac.compare_digest(sign(text), signature or "")


def audio_url(text: str) -> str | None:
    """URL assinada para ouvir o texto, ou None se o TTS estiver desligado."""
    text = text.strip()[:MAX_TEXT_CHARS]
    if not settings.tts_enabled or not text:
        return None
    return "/fala?" + urlencode({"t": text, "s": sign(text)})


async def synthesize_mp3(text: str) -> bytes | None:
    """Gera o MP3 (com cache em disco). Retorna None em falha."""
    key = hashlib.sha256(f"{settings.tts_voice}|{text}".encode()).hexdigest()[:32]
    path = settings.audio_dir / f"{key}.mp3"
    if path.exists():
        return path.read_bytes()
    import edge_tts

    data = b""
    for attempt in (1, 2):  # o servidor de voz às vezes derruba a 1ª conexão
        try:
            chunks: list[bytes] = []
            async for chunk in edge_tts.Communicate(text, settings.tts_voice).stream():
                if chunk.get("type") == "audio":
                    chunks.append(chunk["data"])
            data = b"".join(chunks)
            break
        except Exception as exc:  # noqa: BLE001 - qualquer falha cai no plano B do navegador
            log.warning("TTS falhou (tentativa %s): %s", attempt, exc)
            await asyncio.sleep(0.3)
    if not data:
        return None
    try:
        settings.audio_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except OSError:
        pass  # cache em disco é só otimização
    return data
