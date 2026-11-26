"""Orquestra a verificação: entrada → alegação → camadas 1 e 2 → veredito → áudio."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date

from app import storage
from app.config import settings
from app.models import CheckResult, Claim, Source, Verdict
from app.services import factcheck, llm, tts
from app.services.local_sources import get_index
from app.services.stt import AUDIO_EXTENSIONS, TranscriptionUnavailable, transcribe

log = logging.getLogger(__name__)


class InputError(ValueError):
    """Entrada inválida; a mensagem é mostrada para a pessoa."""


@dataclass
class Upload:
    filename: str
    content_type: str
    data: bytes

    @property
    def is_audio(self) -> bool:
        ext = "." + self.filename.rsplit(".", 1)[-1].lower() if "." in self.filename else ""
        return self.content_type.startswith("audio/") or ext in AUDIO_EXTENSIONS or self.content_type == "video/webm"

    @property
    def is_image(self) -> bool:
        return self.content_type.startswith("image/")


async def _to_text(text: str, upload: Upload | None) -> tuple[str, str, str | None, list[str]]:
    """Retorna (texto, tipo_de_entrada, transcrição, avisos)."""
    notes: list[str] = []
    if upload and upload.data:
        if upload.is_audio:
            try:
                transcript = await transcribe(upload.filename, upload.data)
            except TranscriptionUnavailable as exc:
                raise InputError(f"{exc} Você pode digitar a mensagem no campo de texto.") from exc
            combined = f"{text}\n{transcript}".strip() if text else transcript
            return combined, "audio", transcript, notes
        if upload.is_image:
            extracted = await llm.image_to_text(upload.data, upload.content_type)
            if not extracted:
                raise InputError(
                    "Não conseguimos ler o texto da imagem. Você pode digitar a mensagem no campo de texto."
                )
            combined = f"{text}\n{extracted}".strip() if text else extracted
            return combined, "imagem", extracted, notes
        raise InputError("Tipo de arquivo não aceito. Envie um áudio (como os do WhatsApp) ou uma imagem.")
    if not text.strip():
        raise InputError("Escreva a mensagem, grave um áudio ou envie um arquivo para verificar.")
    return text.strip(), "texto", None, notes


def _apply_guards(raw: dict, claim: Claim, sources: list[Source]) -> tuple[Verdict, list[Source], str, str, str]:
    """Regras que o código garante, independentemente do que o modelo disse."""
    by_id = {s.id: s for s in sources}
    used = [by_id[i] for i in raw.get("source_ids", []) if i in by_id]
    try:
        verdict = Verdict(raw.get("verdict", "nao_verificado"))
    except ValueError:
        verdict = Verdict.NAO_VERIFICADO
    headline = (raw.get("headline") or "").strip()
    summary = (raw.get("summary") or "").strip()
    what_to_do = (raw.get("what_to_do") or "").strip()

    # 1) Sem fonte, não há veredito forte.
    if verdict != Verdict.NAO_VERIFICADO and not used:
        verdict = Verdict.NAO_VERIFICADO
        headline = "Não encontramos fonte confiável que confirme ou negue isso."
        summary = "Nenhuma fonte oficial ou checagem encontrada trata exatamente deste assunto."
        what_to_do = "Não compartilhe por enquanto. Procure os canais oficiais abaixo."
    # 2) Alegação sem fato a checar.
    if not claim.checkable and verdict != Verdict.NAO_VERIFICADO:
        verdict = Verdict.NAO_VERIFICADO
    # Mostra as fontes usadas primeiro e, depois, as outras encontradas (transparência).
    ordered = used + [s for s in sources if s not in used]
    return verdict, ordered, headline, summary, what_to_do


async def check(text: str = "", upload: Upload | None = None, today: date | None = None) -> CheckResult:
    if upload and len(upload.data) > settings.max_upload_mb * 1024 * 1024:
        raise InputError(f"O arquivo é muito grande. O limite é {settings.max_upload_mb} MB.")

    key = storage.input_key("file", upload.data) if upload and upload.data else storage.input_key("text", text)
    if settings.demo_mode:
        cached = storage.get_cached(key)
        if cached:
            return cached

    # Atualiza os feeds RSS (se vencidos) enquanto o LLM trabalha: não soma tempo de espera.
    # Feito aqui, e não numa tarefa de fundo, porque em servidores serverless (Vercel)
    # tarefas de fundo ficam congeladas entre requisições.
    index = get_index()
    feeds_task = asyncio.create_task(index.refresh_feeds())

    full_text, kind, transcript, notes = await _to_text(text, upload)
    claim = await llm.extract_claim(full_text)
    try:
        await asyncio.wait_for(feeds_task, timeout=3)
    except Exception:  # noqa: BLE001 - feeds são opcionais
        log.info("Feeds RSS não atualizados a tempo; seguindo sem eles.")

    query_text = " ".join([claim.claim, *claim.queries, claim.original_text[:500]])
    fc_sources, local_sources = await asyncio.gather(
        factcheck.search_claims(claim.queries),
        asyncio.to_thread(index.search, query_text, claim.topic),
    )
    sources = [*local_sources, *fc_sources]  # oficiais locais primeiro

    raw = await llm.write_verdict(claim, sources, today) if settings.has_llm else None
    if raw is None:
        raw = llm.heuristic_verdict(claim, sources)
        if settings.has_llm:
            notes.append("O assistente de texto ficou indisponível; usamos a regra automática.")
    verdict, ordered, headline, summary, what_to_do = _apply_guards(raw, claim, sources)

    result = CheckResult(
        verdict=verdict,
        headline=headline,
        summary=summary,
        what_to_do=what_to_do,
        claim=claim,
        sources=ordered,
        transcript=transcript,
        input_kind=kind,
        notes=notes,
    )
    result.audio_url = tts.audio_url(result.spoken_text)  # gerado só quando a pessoa der play

    try:
        storage.log_rumor(result)
        storage.put_cached(key, result)
    except Exception as exc:  # noqa: BLE001 - nunca derrubar a resposta por causa do log
        log.warning("Falha ao salvar radar/cache: %s", exc)
    return result
