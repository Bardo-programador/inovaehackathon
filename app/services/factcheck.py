"""Camada 1: Google Fact Check Tools API (checagens já publicadas, formato ClaimReview)."""

from __future__ import annotations

import logging
import unicodedata

import httpx

from app.config import settings
from app.models import Source

log = logging.getLogger(__name__)

SEARCH_URL = "https://factchecktools.googleapis.com/v1alpha1/claims:search"


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


# Palavras usadas pelos checadores brasileiros → nosso veredito.
_FALSE_WORDS = ("falso", "fake", "enganoso", "mentira", "inveridico", "boato", "golpe", "false", "pants on fire")
_OUTDATED_WORDS = (
    "fora de contexto", "sem contexto", "exagerado", "distorcido", "impreciso",
    "desatualizado", "parcialmente", "em parte", "misleading", "missing context",
    "insustentavel", "contraditorio",
)
_TRUE_WORDS = ("verdadeiro", "verdade", "correto", "confirmado", "true")


def rating_to_verdict(rating: str | None) -> str | None:
    """Mapeia a classificação textual de um checador para nosso veredito."""
    if not rating:
        return None
    r = _norm(rating)
    if any(w in r for w in _OUTDATED_WORDS):
        return "desatualizado"
    if any(w in r for w in _FALSE_WORDS):
        return "falso"
    if any(w in r for w in _TRUE_WORDS):
        return "confirmado"
    return None


async def search_claims(queries: list[str], max_results: int = 5) -> list[Source]:
    """Busca checagens para cada consulta e junta os resultados sem repetir URL."""
    if not settings.google_factcheck_key or not queries:
        return []
    found: list[Source] = []
    seen: set[str] = set()
    async with httpx.AsyncClient(timeout=8.0) as client:
        for query in queries[:3]:
            try:
                resp = await client.get(
                    SEARCH_URL,
                    params={
                        "query": query,
                        "languageCode": "pt",
                        "pageSize": 10,
                        "key": settings.google_factcheck_key,
                    },
                )
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                log.warning("Fact Check API falhou para %r: %s", query, exc)
                continue
            for item in resp.json().get("claims", []):
                for review in item.get("claimReview", [])[:1]:
                    url = review.get("url")
                    if not url or url in seen:
                        continue
                    seen.add(url)
                    found.append(
                        Source(
                            id=f"fc{len(found) + 1}",
                            kind="factcheck",
                            publisher=(review.get("publisher") or {}).get("name") or "Checador",
                            title=review.get("title") or item.get("text") or "Checagem",
                            url=url,
                            date=(review.get("reviewDate") or item.get("claimDate") or "")[:10] or None,
                            rating=review.get("textualRating"),
                            snippet=item.get("text"),
                        )
                    )
            if len(found) >= max_results:
                break
    return found[:max_results]
