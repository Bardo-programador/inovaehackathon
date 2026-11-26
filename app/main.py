"""Confere Recife – aplicação web (FastAPI + Jinja).

As páginas são HTML completo gerado no servidor: funcionam sem JavaScript, com leitores de
tela e podem ser avaliadas por ferramentas como o ASES. O JavaScript só melhora a experiência
(gravar áudio, enviar sem recarregar, player com velocidade).
"""

from __future__ import annotations

import logging
from datetime import date

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import storage
from app.config import BASE_DIR, IS_VERCEL, settings
from app.models import TOPICS, VERDICT_INFO, Verdict
from app.pipeline import InputError, Upload, check
from app.services import tts
from app.services.local_sources import get_index

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("confere")

if IS_VERCEL and not __import__("os").getenv("APP_SECRET"):
    log.warning("APP_SECRET não definido: links de áudio podem falhar entre instâncias.")

app = FastAPI(title="Confere Recife", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.globals.update(
    TOPICS=TOPICS,
    VERDICT_INFO=VERDICT_INFO,
    Verdict=Verdict,
    settings=settings,
    get_channels=lambda topic: get_index().official_channels(topic),
)


def _fmt_date(value: str | None) -> str:
    if not value:
        return ""
    try:
        return date.fromisoformat(value[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return value


templates.env.filters["data_br"] = _fmt_date


def _wants_fragment(request: Request) -> bool:
    return request.headers.get("x-requested-with") == "fetch"


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"page": "inicio"})


@app.post("/verificar", response_class=HTMLResponse)
async def verificar(
    request: Request,
    texto: str = Form(""),
    arquivo: UploadFile | None = File(None),
    origem: str = Form("formulario"),
):
    upload = None
    if arquivo is not None and arquivo.filename:
        upload = Upload(
            filename=arquivo.filename,
            content_type=arquivo.content_type or "application/octet-stream",
            data=await arquivo.read(),
        )
    context: dict = {"page": "inicio", "texto": texto, "origem": origem}
    status = 200
    try:
        result = await check(texto, upload)
        context["result"] = result
        # O áudio nunca toca sozinho pelo HTML; o app.js decide (só após envio por voz ou modo voz).
    except InputError as exc:
        context["error"] = str(exc)
        status = 422
    except Exception:  # noqa: BLE001
        log.exception("Falha inesperada na verificação")
        context["error"] = "Algo deu errado do nosso lado. Tente de novo em instantes."
        status = 500

    template = "_resultado.html" if _wants_fragment(request) else "index.html"
    return templates.TemplateResponse(request, template, context, status_code=status)


@app.get("/radar", response_class=HTMLResponse)
async def radar(request: Request):
    rows = storage.radar_rows()
    return templates.TemplateResponse(request, "radar.html", {"page": "radar", "rows": rows})


@app.get("/acessibilidade", response_class=HTMLResponse)
async def acessibilidade(request: Request):
    return templates.TemplateResponse(request, "acessibilidade.html", {"page": "acessibilidade"})


@app.get("/sobre", response_class=HTMLResponse)
async def sobre(request: Request):
    return templates.TemplateResponse(request, "sobre.html", {"page": "sobre"})


@app.get("/fala")
async def fala(t: str = Query(..., max_length=tts.MAX_TEXT_CHARS), s: str = Query(...)):
    """Áudio (MP3) da resposta, gerado sob demanda. Só aceita textos assinados pelo servidor."""
    if not settings.tts_enabled or not tts.verify(t, s):
        return Response(status_code=403)
    data = await tts.synthesize_mp3(t)
    if data is None:
        # O navegador cai para a voz própria (speechSynthesis) quando o áudio falha.
        return Response(status_code=503, headers={"Retry-After": "30"})
    return Response(
        data,
        media_type="audio/mpeg",
        # Mesmo texto + assinatura = mesmo áudio: a CDN pode guardar por bastante tempo.
        headers={"Cache-Control": "public, max-age=86400, s-maxage=604800, immutable"},
    )


@app.get("/status")
async def status():
    """Mostra quais serviços estão configurados (útil antes da demo)."""
    return JSONResponse(
        {
            "llm_openrouter": settings.has_llm,
            "modelo": settings.llm_model,
            "modelos_reserva": list(settings.llm_fallback_models),
            "transcricao_groq": bool(settings.groq_api_key),
            "google_fact_check": bool(settings.google_factcheck_key),
            "tts": settings.tts_enabled,
            "vercel": IS_VERCEL,
            "limite_upload_mb": settings.max_upload_mb,
            "modo_demo": settings.demo_mode,
            "avisos_locais": len(get_index().notices),
            "itens_rss": len(get_index()._feed_items),
        }
    )
