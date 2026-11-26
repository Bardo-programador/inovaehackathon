"""Texto → fala com edge-tts (vozes neurais gratuitas em pt-BR). Gera MP3 com cache em disco.

Se falhar (sem internet, por exemplo), a página usa a voz do próprio navegador.
"""

from __future__ import annotations

import hashlib
import logging

from app.config import settings

log = logging.getLogger(__name__)


def audio_name(text: str) -> str:
    key = f"{settings.tts_voice}|{text}".encode()
    return hashlib.sha256(key).hexdigest()[:32] + ".mp3"


async def synthesize(text: str) -> str | None:
    """Gera o MP3 e devolve a URL pública (/audio/<arquivo>.mp3), ou None em falha."""
    if not settings.tts_enabled or not text.strip():
        return None
    settings.audio_dir.mkdir(parents=True, exist_ok=True)
    name = audio_name(text)
    path = settings.audio_dir / name
    if not path.exists():
        try:
            import edge_tts

            tmp = path.with_suffix(".part")
            await edge_tts.Communicate(text, settings.tts_voice).save(str(tmp))
            tmp.rename(path)
        except Exception as exc:  # noqa: BLE001 - qualquer falha cai no plano B do navegador
            log.warning("TTS falhou: %s", exc)
            return None
    return f"/audio/{name}"
