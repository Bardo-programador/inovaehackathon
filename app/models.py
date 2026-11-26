"""Estruturas de dados do fluxo de verificação."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum


class Verdict(StrEnum):
    CONFIRMADO = "confirmado"
    DESATUALIZADO = "desatualizado"
    NAO_VERIFICADO = "nao_verificado"
    FALSO = "falso"


# Rótulo + ícone + descrição curta. A cor nunca é a única pista (WCAG 1.4.1).
VERDICT_INFO: dict[Verdict, dict[str, str]] = {
    Verdict.CONFIRMADO: {
        "label": "Confirmado",
        "icon": "check",
        "short": "Fontes oficiais ou checadores confirmam esta informação.",
    },
    Verdict.DESATUALIZADO: {
        "label": "Desatualizado ou fora de contexto",
        "icon": "clock",
        "short": "A informação já foi verdade, ou é verdade só em parte.",
    },
    Verdict.NAO_VERIFICADO: {
        "label": "Não verificado",
        "icon": "question",
        "short": "Não encontramos fonte confiável. Não compartilhe ainda.",
    },
    Verdict.FALSO: {
        "label": "Falso ou contradito",
        "icon": "cross",
        "short": "Fontes oficiais ou checadores dizem o contrário.",
    },
}


TOPICS = {
    "saude": "Saúde",
    "chuva_enchente": "Chuvas e alagamentos",
    "transporte": "Transporte",
    "golpe": "Golpes",
    "servicos_publicos": "Serviços públicos",
    "seguranca": "Segurança",
    "outro": "Outros assuntos",
}


@dataclass
class Source:
    id: str
    kind: str  # "factcheck" | "oficial" | "noticia"
    publisher: str
    title: str
    url: str
    date: str | None = None
    rating: str | None = None  # classificação textual do checador, se houver
    snippet: str | None = None


@dataclass
class Claim:
    original_text: str
    claim: str
    queries: list[str]
    topic: str = "outro"
    place: str | None = None
    checkable: bool = True


@dataclass
class CheckResult:
    verdict: Verdict
    headline: str
    summary: str
    what_to_do: str
    claim: Claim
    sources: list[Source] = field(default_factory=list)
    transcript: str | None = None
    input_kind: str = "texto"  # texto | audio | imagem
    audio_url: str | None = None
    notes: list[str] = field(default_factory=list)  # avisos técnicos (ex.: serviço indisponível)
    from_cache: bool = False

    @property
    def info(self) -> dict[str, str]:
        return VERDICT_INFO[self.verdict]

    @property
    def spoken_text(self) -> str:
        label = self.info["label"]
        return f"Resultado: {label}. {self.headline} {self.summary} {self.what_to_do}".strip()

    def to_dict(self) -> dict:
        data = asdict(self)
        data["verdict"] = self.verdict.value
        return data

    @classmethod
    def from_dict(cls, data: dict) -> CheckResult:
        data = dict(data)
        data["verdict"] = Verdict(data["verdict"])
        data["claim"] = Claim(**data["claim"])
        data["sources"] = [Source(**s) for s in data.get("sources", [])]
        return cls(**data)
