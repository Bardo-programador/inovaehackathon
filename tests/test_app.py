from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import pipeline
from app.main import app
from app.models import Claim, Source, Verdict
from app.services import llm
from app.services.factcheck import rating_to_verdict
from app.services.local_sources import get_index
from tests.a11y_lint import check_html

client = TestClient(app)

TAPACURA = "URGENTE!!! estão dizendo que a barragem de Tapacurá rompeu e o pessoal da Várzea tem que sair de casa agora"


# ------------------------------------------------------------------ páginas e acessibilidade

@pytest.mark.parametrize("path", ["/", "/radar", "/sobre", "/acessibilidade"])
def test_pages_pass_a11y_lint(path):
    resp = client.get(path)
    assert resp.status_code == 200
    assert check_html(resp.text) == []


def test_result_page_passes_a11y_lint():
    resp = client.post("/verificar", data={"texto": TAPACURA})
    assert resp.status_code == 200
    assert check_html(resp.text) == []
    assert "<title>Resultado:" in resp.text
    assert "autoplay" not in resp.text


def test_error_page_marks_field_invalid():
    resp = client.post("/verificar", data={"texto": "   "})
    assert resp.status_code == 422
    assert check_html(resp.text) == []
    assert 'aria-invalid="true"' in resp.text
    assert 'aria-describedby="texto-dica erro-envio"' in resp.text
    assert 'id="erro-envio"' in resp.text


def test_fragment_for_fetch_requests():
    resp = client.post("/verificar", data={"texto": TAPACURA}, headers={"X-Requested-With": "fetch"})
    assert resp.status_code == 200
    assert "<html" not in resp.text
    assert 'id="resultado-titulo"' in resp.text
    assert check_html(resp.text, fragment=True) == []


def test_unsupported_file_type():
    resp = client.post(
        "/verificar",
        data={"texto": ""},
        files={"arquivo": ("planilha.xlsx", b"PK...", "application/vnd.ms-excel")},
    )
    assert resp.status_code == 422
    assert "Tipo de arquivo não aceito" in resp.text


def test_audio_without_groq_key_gives_friendly_error():
    resp = client.post("/verificar", files={"arquivo": ("audio.opus", b"OggS....", "audio/ogg")})
    assert resp.status_code == 422
    assert "GROQ_API_KEY" in resp.text


def test_radar_lists_checked_rumor():
    client.post("/verificar", data={"texto": "Prefeitura está cobrando taxa por Pix no WhatsApp para cadastro do auxílio"})
    resp = client.get("/radar")
    assert "Pix" in resp.text
    assert check_html(resp.text) == []


def test_status_endpoint():
    data = client.get("/status").json()
    assert data["llm_openrouter"] is False
    assert data["avisos_locais"] >= 1


# ------------------------------------------------------------------ regras de negócio

@pytest.mark.parametrize(
    "rating, expected",
    [
        ("Falso", "falso"),
        ("É falso", "falso"),
        ("Enganoso", "falso"),
        ("Fora de contexto", "desatualizado"),
        ("Verdadeiro, mas…", "confirmado"),
        ("Verdadeiro", "confirmado"),
        ("Exagerado", "desatualizado"),
        ("Sem classificação clara", None),
        (None, None),
    ],
)
def test_rating_to_verdict(rating, expected):
    assert rating_to_verdict(rating) == expected


def test_local_search_finds_relevant_notice():
    found = get_index().search(TAPACURA, "chuva_enchente")
    assert found and found[0].id == "loc2"
    assert "exemplo" in found[0].title


def test_local_search_ignores_unrelated_text():
    assert get_index().search("receita de bolo de rolo com goiabada", "outro") == []


def _claim(checkable=True):
    return Claim(original_text="x", claim="x", queries=["x"], topic="outro", checkable=checkable)


def test_guard_strong_verdict_without_source_becomes_unverified():
    raw = {"verdict": "falso", "headline": "É falso.", "summary": "", "what_to_do": "", "source_ids": ["inventada"]}
    verdict, ordered, headline, *_ = pipeline._apply_guards(raw, _claim(), [])
    assert verdict is Verdict.NAO_VERIFICADO
    assert "Não encontramos" in headline


def test_guard_keeps_verdict_with_valid_source_and_orders_used_first():
    s1 = Source(id="a", kind="oficial", publisher="P", title="T1", url="https://exemplo.gov.br/1")
    s2 = Source(id="b", kind="factcheck", publisher="Q", title="T2", url="https://exemplo.org/2")
    raw = {"verdict": "falso", "headline": "h", "summary": "s", "what_to_do": "w", "source_ids": ["b"]}
    verdict, ordered, *_ = pipeline._apply_guards(raw, _claim(), [s1, s2])
    assert verdict is Verdict.FALSO
    assert [s.id for s in ordered] == ["b", "a"]


def test_guard_uncheckable_claim_is_unverified():
    s1 = Source(id="a", kind="oficial", publisher="P", title="T1", url="https://exemplo.gov.br/1")
    raw = {"verdict": "confirmado", "headline": "h", "summary": "s", "what_to_do": "w", "source_ids": ["a"]}
    verdict, *_ = pipeline._apply_guards(raw, _claim(checkable=False), [s1])
    assert verdict is Verdict.NAO_VERIFICADO


def test_heuristic_verdict_uses_factchecker_rating():
    s = Source(id="fc1", kind="factcheck", publisher="Lupa", title="t", url="https://x", rating="Falso")
    raw = llm.heuristic_verdict(_claim(), [s])
    assert raw["verdict"] == "falso" and raw["source_ids"] == ["fc1"]


@pytest.mark.asyncio
async def test_pipeline_with_mocked_llm(monkeypatch):
    """Simula o LLM para testar o fluxo completo sem rede."""

    async def fake_structured(system, content, schema, max_tokens=4000, **_):
        if schema is llm.CLAIM_SCHEMA:
            return {
                "claim": "A barragem de Tapacurá rompeu e a Várzea deve ser evacuada.",
                "queries": ["barragem Tapacurá rompeu"],
                "topic": "chuva_enchente",
                "place": "Várzea, Recife",
                "checkable": True,
            }
        return {
            "verdict": "falso",
            "headline": "A barragem de Tapacurá não rompeu.",
            "summary": "A Defesa Civil diz que a barragem opera normalmente e não há ordem para sair de casa.",
            "what_to_do": "Não compartilhe esse áudio. Em emergência, ligue 199.",
            "source_ids": ["loc2"],
        }

    monkeypatch.setattr(llm, "_structured", fake_structured)
    monkeypatch.setattr(pipeline, "settings", _SettingsWithLLM())
    result = await pipeline.check(TAPACURA, today=date(2026, 11, 26))
    assert result.verdict is Verdict.FALSO
    assert result.sources[0].id == "loc2"
    assert result.claim.place == "Várzea, Recife"
    assert "Falso" in result.spoken_text


class _SettingsWithLLM:
    has_llm = True
    demo_mode = False
    max_upload_mb = 15


# ------------------------------------------------------------------ OpenRouter (sem rede)

class _LLMSettings:
    has_llm = True
    openrouter_api_key = "sk-or-teste"
    openrouter_url = "https://openrouter.test/api/v1/chat/completions"
    llm_model = "anthropic/claude-haiku-5.5"
    llm_fallback_models = ("google/gemini-2.5-flash",)
    llm_reasoning_effort = "low"


def _mock_openrouter(monkeypatch, responder):
    import httpx

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = __import__("json").loads(request.content)
        seen["auth"] = request.headers.get("authorization")
        return responder(request)

    monkeypatch.setattr(llm, "settings", _LLMSettings())
    monkeypatch.setattr(llm, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return seen


def _chat(content, finish="stop"):
    import httpx

    return lambda _req: httpx.Response(
        200,
        json={"model": "anthropic/claude-haiku-5.5",
              "choices": [{"finish_reason": finish, "message": {"role": "assistant", "content": content}}]},
    )


@pytest.mark.asyncio
async def test_openrouter_request_shape_and_parse(monkeypatch):
    payload = '{"claim": "A barragem rompeu.", "queries": ["barragem Tapacurá"], "topic": "chuva_enchente", "place": null, "checkable": true}'
    seen = _mock_openrouter(monkeypatch, _chat(payload))
    claim = await llm.extract_claim("a barragem rompeu!!!")
    assert claim.claim == "A barragem rompeu." and claim.topic == "chuva_enchente"
    body = seen["body"]
    assert seen["auth"] == "Bearer sk-or-teste"
    assert body["model"] == "anthropic/claude-haiku-5.5"
    assert body["models"] == ["anthropic/claude-haiku-5.5", "google/gemini-2.5-flash"]
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["provider"] == {"require_parameters": True}
    assert body["messages"][0]["role"] == "system"
    assert "temperature" not in body


@pytest.mark.asyncio
async def test_openrouter_image_uses_data_url(monkeypatch):
    seen = _mock_openrouter(monkeypatch, _chat('{"text": "Prefeitura pede Pix"}'))
    text = await llm.image_to_text(b"\x89PNG fake", "image/png")
    assert text == "Prefeitura pede Pix"
    parts = seen["body"]["messages"][1]["content"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")


@pytest.mark.asyncio
async def test_openrouter_fenced_json_is_accepted(monkeypatch):
    _mock_openrouter(monkeypatch, _chat('```json\n{"text": "ok"}\n```'))
    assert await llm.image_to_text(b"x", "image/jpeg") == "ok"


@pytest.mark.asyncio
@pytest.mark.parametrize("responder", [
    _chat('{"claim": "x"', finish="length"),          # truncado
    _chat("não é json"),                               # lixo
    lambda _r: __import__("httpx").Response(402, json={"error": {"message": "sem créditos"}}),
    lambda _r: __import__("httpx").Response(200, json={"error": {"message": "falhou"}}),
])
async def test_openrouter_failures_fall_back_to_heuristic(monkeypatch, responder):
    _mock_openrouter(monkeypatch, responder)
    claim = await llm.extract_claim("Estão dizendo que a barragem de Tapacurá rompeu. Saiam de casa.")
    assert claim.topic == "chuva_enchente"  # heurística assumiu
    assert claim.claim.startswith("Estão dizendo")


# ------------------------------------------------------------------ áudio sob demanda (/fala)

class _TTSSettings:
    tts_enabled = True
    app_secret = "segredo-de-teste"
    tts_voice = "pt-BR-FranciscaNeural"


def test_fala_rejects_unsigned_text():
    assert client.get("/fala", params={"t": "olá", "s": "errada"}).status_code == 403


def test_fala_serves_signed_audio_with_cache_headers(monkeypatch):
    from app import main
    from app.services import tts

    monkeypatch.setattr(tts, "settings", _TTSSettings())
    monkeypatch.setattr(main, "settings", _TTSSettings())

    async def fake_mp3(text):
        return b"ID3fake-mp3"

    monkeypatch.setattr(tts, "synthesize_mp3", fake_mp3)
    url = tts.audio_url("Resultado: Falso. A barragem não rompeu.")
    assert url.startswith("/fala?t=")
    resp = client.get(url)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "audio/mpeg"
    assert "s-maxage" in resp.headers["cache-control"]
    assert resp.content == b"ID3fake-mp3"
    # Texto adulterado com a assinatura antiga é recusado.
    assert client.get(url.replace("rompeu", "explodiu")).status_code == 403


def test_fala_returns_503_when_tts_fails(monkeypatch):
    from app import main
    from app.services import tts

    monkeypatch.setattr(tts, "settings", _TTSSettings())
    monkeypatch.setattr(main, "settings", _TTSSettings())

    async def broken(text):
        return None

    monkeypatch.setattr(tts, "synthesize_mp3", broken)
    assert client.get(tts.audio_url("teste")).status_code == 503


def test_upload_limit_is_exposed_to_browser():
    assert 'data-max-mb="' in client.get("/").text
