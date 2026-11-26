"""Confere Recife – aplicação web (FastAPI + Jinja).

As páginas são HTML completo gerado no servidor: funcionam sem JavaScript, com leitores de
tela e podem ser avaliadas por ferramentas como o ASES. O JavaScript só melhora a experiência
(gravar áudio, enviar sem recarregar, player com velocidade).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import storage
from app.config import BASE_DIR, settings
from app.models import TOPICS, VERDICT_INFO, Verdict
from app.pipeline import InputError, Upload, check
from app.services.local_sources import FEED_TTL_SECONDS, get_index

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("confere")


async def _feeds_loop() -> None:
    index = get_index()
    while True:
        with contextlib.suppress(Exception):
            await index.refresh_feeds(force=True)
        await asyncio.sleep(FEED_TTL_SECONDS)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.audio_dir.mkdir(parents=True, exist_ok=True)
    task = asyncio.create_task(_feeds_loop())
    yield
    task.cancel()


app = FastAPI(title="Confere Recife", lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
settings.audio_dir.mkdir(parents=True, exist_ok=True)
app.mount("/audio", StaticFiles(directory=settings.audio_dir), name="audio")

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
            "modo_demo": settings.demo_mode,
            "avisos_locais": len(get_index().notices),
            "itens_rss": len(get_index()._feed_items),
        }
    )
