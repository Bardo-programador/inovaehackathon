"""Fala → texto com Whisper hospedado na Groq (camada gratuita, muito rápida)."""

from __future__ import annotations

import logging

from app.config import settings

log = logging.getLogger(__name__)

AUDIO_EXTENSIONS = {".ogg", ".opus", ".oga", ".mp3", ".m4a", ".wav", ".webm", ".mp4", ".aac", ".flac"}


class TranscriptionUnavailable(RuntimeError):
    """Sem chave da Groq ou falha no serviço."""


async def transcribe(filename: str, data: bytes) -> str:
    if not settings.groq_api_key:
        raise TranscriptionUnavailable(
            "A transcrição de áudio não está configurada (falta GROQ_API_KEY)."
        )
    from groq import AsyncGroq, GroqError

    # Áudios do WhatsApp chegam como .opus/.oga; o Whisper aceita como .ogg.
    name = filename or "audio.ogg"
    if name.lower().endswith((".opus", ".oga")):
        name = name.rsplit(".", 1)[0] + ".ogg"

    client = AsyncGroq(api_key=settings.groq_api_key, timeout=60.0)
    try:
        result = await client.audio.transcriptions.create(
            file=(name, data),
            model=settings.groq_stt_model,
            language="pt",
            response_format="json",
        )
    except GroqError as exc:
        log.warning("Falha na transcrição: %s", exc)
        raise TranscriptionUnavailable("Não conseguimos transcrever o áudio agora.") from exc
    text = (getattr(result, "text", "") or "").strip()
    if not text:
        raise TranscriptionUnavailable("Não ouvimos nenhuma fala no áudio.")
    return text
