"""Gera arquivos HTML de cada estado das páginas para avaliar no ASES.

O ASES lê o HTML estático, sem rodar JavaScript, e a versão online não acessa
localhost. Este script salva cada estado (página inicial, os 4 vereditos, erro, radar…)
em ases/, pronto para usar a opção "Upload de arquivo" ou "Código fonte" do ASES.

Uso:
    uv run python scripts/exportar_ases.py
    uv run python scripts/exportar_ases.py --base-url https://seu-app.onrender.com
      (troca /static/... por URLs absolutas, para o CSS carregar fora do servidor)
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="confere-ases-"))
os.environ["TTS_ENABLED"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

from app import storage  # noqa: E402
from app.main import app  # noqa: E402
from app.models import CheckResult, Claim, Source, Verdict  # noqa: E402

OUT = ROOT / "ases"

CLAIM = Claim(
    original_text="Estão dizendo que a barragem de Tapacurá rompeu e o pessoal da Várzea tem que sair de casa.",
    claim="A barragem de Tapacurá rompeu e a Várzea deve ser evacuada.",
    queries=["barragem Tapacurá rompeu"],
    topic="chuva_enchente",
    place="Várzea, Recife",
)
SOURCES = [
    Source(id="loc2", kind="oficial", publisher="Defesa Civil de Pernambuco",
           title="Barragem de Tapacurá opera normalmente (exemplo de demonstração)",
           url="https://www.apac.pe.gov.br/", date="2026-11-25",
           snippet="A barragem opera dentro da normalidade."),
    Source(id="fc1", kind="factcheck", publisher="Agência Lupa",
           title="É falso que barragem rompeu no Recife (exemplo)", url="https://www.agencialupa.org/",
           date="2026-11-25", rating="Falso"),
]

STATES: dict[Verdict, tuple[str, str, str]] = {
    Verdict.FALSO: ("A barragem de Tapacurá não rompeu.",
                    "A Defesa Civil diz que a barragem opera normalmente.",
                    "Não compartilhe esse áudio. Em emergência, ligue 199."),
    Verdict.CONFIRMADO: ("Sim, há alerta de chuva forte para o Recife.",
                         "A APAC publicou alerta para as próximas 24 horas.",
                         "Evite áreas de alagamento e encostas."),
    Verdict.DESATUALIZADO: ("Esse mutirão de vacinação já terminou.",
                            "Ele aconteceu em maio. Hoje a vacina está nos postos de saúde.",
                            "Procure o posto de saúde mais perto."),
    Verdict.NAO_VERIFICADO: ("Não encontramos fonte confiável sobre isso.",
                             "Nenhum órgão oficial nem agência de checagem falou sobre este assunto ainda.",
                             "Não compartilhe por enquanto."),
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="", help="URL pública do app, para links absolutos de CSS/JS")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    client = TestClient(app)
    base = args.base_url.rstrip("/")

    def save(name: str, html: str) -> None:
        if base:
            html = html.replace('href="/static/', f'href="{base}/static/').replace('src="/static/', f'src="{base}/static/')
        (OUT / name).write_text(html, encoding="utf-8")
        print(f"  {OUT.name}/{name}")

    print("Gerando páginas para o ASES:")
    for path, name in [("/", "01-inicio.html"), ("/sobre", "02-como-funciona.html"),
                       ("/acessibilidade", "03-acessibilidade.html")]:
        save(name, client.get(path).text)

    # Cada veredito: injeta um resultado pronto no cache e usa o modo demo.
    import app.pipeline as pipeline

    class _Demo:
        demo_mode = True
        max_upload_mb = 15

    original = pipeline.settings
    pipeline.settings = _Demo()
    try:
        for i, (verdict, (headline, summary, todo)) in enumerate(STATES.items(), start=4):
            text = f"estado de teste {verdict.value}"
            result = CheckResult(
                verdict=verdict, headline=headline, summary=summary, what_to_do=todo, claim=CLAIM,
                sources=[] if verdict is Verdict.NAO_VERIFICADO else SOURCES,
                transcript=CLAIM.original_text if verdict is Verdict.FALSO else None,
                input_kind="audio" if verdict is Verdict.FALSO else "texto",
                audio_url="/static/exemplo.mp3" if verdict is Verdict.FALSO else None,
            )
            storage.put_cached(storage.input_key("text", text), result)
            storage.log_rumor(result)
            save(f"{i:02d}-resultado-{verdict.value}.html", client.post("/verificar", data={"texto": text}).text)
    finally:
        pipeline.settings = original

    save("08-erro.html", client.post("/verificar", data={"texto": ""}).text)
    save("09-radar.html", client.get("/radar").text)
    print("\nNo ASES (https://asesweb.governoeletronico.gov.br): escolha 'Upload de arquivo' ou cole o código.")


if __name__ == "__main__":
    main()
