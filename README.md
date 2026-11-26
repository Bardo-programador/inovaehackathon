# Confere Recife

Citizen-facing rumor checker for Recife. Send **text, a voice recording, a WhatsApp voice note or a screenshot** and get a **plain-language verdict** (Confirmado / Desatualizado / Não verificado / Falso) as **text + audio**, always with source links.
Accessibility target: **WCAG 2.1 Level A** (ASES/eMAG used as supporting tool).

## Run

```bash
uv sync
cp .env.example .env          # add keys (all optional)
uv run uvicorn app.main:app --reload
# open http://localhost:8000  –  service status: http://localhost:8000/status
uv run pytest                 # 34 tests, incl. automatic WCAG A lint of every page
```

## How it works

```
input (text | mic | voice note | image)
  → Groq Whisper (audio) / LLM vision via OpenRouter (image)
  → LLM: extract claim + search queries + topic          (fallback: heuristic)
  → Layer 1: Google Fact Check Tools API   ┐ in parallel
  → Layer 2: curated Recife sources + RSS  ┘ (app/data/local_sources.json)
  → LLM: verdict using ONLY those sources                  (fallback: checker ratings)
  → code guards: no source ⇒ "Não verificado"; unknown source ids dropped
  → edge-tts MP3 (fallback: browser speechSynthesis)
  → SQLite: anonymous Rumor Radar + answer cache
```

| Path | What |
|---|---|
| `app/pipeline.py` | Orchestration + guard rules |
| `app/services/` | `stt.py` Groq · `llm.py` OpenRouter (JSON-schema output, model fallbacks) · `factcheck.py` Google · `local_sources.py` Layer 2 · `tts.py` edge-tts |
| `app/data/local_sources.json` | Official channels, RSS feeds, local notices |
| `app/templates/` | Server-rendered HTML (works without JS) |
| `app/static/js/app.js` | Progressive enhancement: mic, fetch submit, focus, player, contrast, voice mode |
| `tests/a11y_lint.py` | Automatic WCAG A checks (lang, title, h1, heading order, labels, alt, link/button names, 2.5.3, autoplay) |
| `scripts/exportar_ases.py` | Exports every page state to `ases/` for ASES |

## ⚠️ Before the demo

1. **Replace the example notices** in `app/data/local_sources.json` (`"exemplo": true`) with **real** notices from APAC, Prefeitura, Defesa Civil, SES-PE, Grande Recife: copy title, date and the exact link, set `exemplo` to `false`. Until then the UI labels them "(exemplo de demonstração)".
2. Warm the cache: run each demo rumor once, then start with `DEMO_MODE=1`.
3. Record a backup video.

## Accessibility

**ASES (support tool):** `uv run python scripts/exportar_ases.py` → upload each file in `ases/` at https://asesweb.governoeletronico.gov.br ("Upload de arquivo"). ASES checks eMAG (≈ WCAG 2.0) on static HTML only.

**Manual WCAG 2.1 A checks** (ASES can't see these):

- [ ] Keyboard only: whole flow with Tab/Enter/Space, focus always visible, focus lands on "Resultado: …" heading (2.1.1, 2.4.3, 2.4.7)
- [ ] NVDA / TalkBack: result heading is announced; status messages ("Verificando…", "Gravando…") are read (4.1.2)
- [ ] Audio never plays on page load; only after mic submission or with "Modo voz" on (1.4.2)
- [ ] Mic is tap-to-start / tap-to-stop, no hold gesture (2.5.1, 2.5.2)
- [ ] Visible labels match accessible names, e.g. "Gravar áudio", "Ouvir" (2.5.3)
- [ ] No single-key shortcuts (only browser accesskeys with modifiers) (2.1.4)
- [ ] Verdicts readable in grayscale / high contrast (icon + text) (1.4.1)
- [ ] Voice note transcript visible under "Ver o texto do áudio" (1.2.1 alternative)
- [ ] Error message is text, next to the field, linked via `aria-describedby` (3.3.1, 3.3.2)
- [ ] Zoom 200% / 320px width: no lost content
