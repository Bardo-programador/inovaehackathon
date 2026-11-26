"""Camada 2: fontes locais do Recife (avisos oficiais curados + feeds RSS confiáveis).

A busca é por palavras-chave sobre uma lista *curada* de fontes. Não buscamos na web
inteira de propósito: só entram domínios oficiais e veículos locais escolhidos pela equipe.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import feedparser
import httpx

from app.config import BASE_DIR
from app.models import Source

log = logging.getLogger(__name__)

DATA_FILE = BASE_DIR / "data" / "local_sources.json"
FEED_TTL_SECONDS = 30 * 60

STOPWORDS = {
    "a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "da", "do", "das", "dos", "e",
    "em", "na", "no", "nas", "nos", "por", "para", "pra", "com", "sem", "que", "se", "ser",
    "esta", "estao", "ta", "vai", "vao", "foi", "sao", "ao", "aos", "ou", "mais", "muito",
    "ja", "nao", "sim", "isso", "isto", "esse", "essa", "este", "aqui", "ali", "la", "todo",
    "todos", "toda", "todas", "gente", "pessoal", "dizendo", "disse", "dizem", "falando",
    "parece", "hoje", "amanha", "agora", "recife", "cidade", "verdade", "mesmo", "como",
    "quem", "qual", "onde", "quando", "tem", "ter", "estar", "pelo", "pela", "sobre",
}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", normalize(text))
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


@dataclass
class Notice:
    id: str
    publisher: str
    title: str
    url: str
    text: str
    topic: str
    date: str | None = None
    keywords: tuple[str, ...] = ()
    example: bool = False  # dado de demonstração: precisa ser trocado por um aviso real
    kind: str = "oficial"

    def to_source(self) -> Source:
        title = self.title + (" (exemplo de demonstração)" if self.example else "")
        return Source(
            id=self.id,
            kind=self.kind,
            publisher=self.publisher,
            title=title,
            url=self.url,
            date=self.date,
            snippet=self.text,
        )


class LocalIndex:
    def __init__(self, path: Path = DATA_FILE) -> None:
        self.path = path
        self.notices: list[Notice] = []
        self.channels: dict[str, list[dict]] = {}
        self.feeds: list[dict] = []
        self._feed_items: list[Notice] = []
        self._feeds_loaded_at = 0.0
        self.reload()

    def reload(self) -> None:
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.channels = raw.get("canais_oficiais", {})
        self.feeds = [f for f in raw.get("feeds", []) if f.get("url")]
        self.notices = [
            Notice(
                id=n["id"],
                publisher=n["publisher"],
                title=n["title"],
                url=n["url"],
                text=n["text"],
                topic=n.get("topic", "outro"),
                date=n.get("date"),
                keywords=tuple(n.get("keywords", [])),
                example=bool(n.get("exemplo", False)),
            )
            for n in raw.get("avisos", [])
        ]

    async def refresh_feeds(self, force: bool = False) -> None:
        """Baixa os feeds RSS configurados (com cache de 30 min). Falhas são ignoradas."""
        if not self.feeds:
            return
        if not force and time.monotonic() - self._feeds_loaded_at < FEED_TTL_SECONDS:
            return
        items: list[Notice] = []
        async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
            results = await asyncio.gather(
                *(client.get(f["url"]) for f in self.feeds), return_exceptions=True
            )
        for feed, resp in zip(self.feeds, results, strict=True):
            if isinstance(resp, BaseException) or resp.status_code >= 400:
                log.warning("Feed indisponível: %s", feed["url"])
                continue
            parsed = feedparser.parse(resp.content)
            for i, entry in enumerate(parsed.entries[:40]):
                date = None
                if getattr(entry, "published_parsed", None):
                    date = time.strftime("%Y-%m-%d", entry.published_parsed)
                items.append(
                    Notice(
                        id=f"rss-{feed.get('id', 'feed')}-{i}",
                        publisher=feed.get("publisher", parsed.feed.get("title", "Fonte local")),
                        title=entry.get("title", ""),
                        url=entry.get("link", feed["url"]),
                        text=re.sub(r"<[^>]+>", " ", entry.get("summary", ""))[:600],
                        topic=feed.get("topic", "outro"),
                        date=date,
                        kind=feed.get("kind", "noticia"),
                    )
                )
        self._feed_items = items
        self._feeds_loaded_at = time.monotonic()

    def search(self, text: str, topic: str | None, limit: int = 4) -> list[Source]:
        query = tokens(text)
        if not query:
            return []
        scored: list[tuple[float, Notice]] = []
        for notice in [*self.notices, *self._feed_items]:
            doc = tokens(f"{notice.title} {notice.text} {' '.join(notice.keywords)}")
            overlap = len(query & doc)
            if overlap == 0:
                continue
            score = overlap / max(3, len(query)) ** 0.5
            if topic and notice.topic == topic:
                score += 0.5
            scored.append((score, notice))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        # Exige pelo menos duas palavras em comum ou o mesmo tema, para evitar ruído.
        good = [n for s, n in scored if s >= 1.0]
        return [n.to_source() for n in good[:limit]]

    def official_channels(self, topic: str | None) -> list[dict]:
        return self.channels.get(topic or "outro") or self.channels.get("outro", [])


_index: LocalIndex | None = None


def get_index() -> LocalIndex:
    global _index
    if _index is None:
        _index = LocalIndex()
    return _index
