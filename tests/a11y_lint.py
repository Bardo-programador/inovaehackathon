"""Verificações automáticas simples de WCAG 2.1 nível A sobre o HTML gerado.

Não substitui o ASES nem a revisão manual: pega regressões óbvias a cada mudança.
"""

from __future__ import annotations

from collections import Counter
from html.parser import HTMLParser

FORM_CONTROLS = {"input", "textarea", "select"}
NON_LABELLED_INPUTS = {"hidden", "submit", "button", "reset", "image"}


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.html_lang: str | None = None
        self.title = ""
        self._in_title = False
        self.ids: list[str] = []
        self.label_for: set[str] = set()
        self.controls: list[dict] = []
        self.headings: list[int] = []
        self.imgs: list[dict] = []
        self.svgs: list[dict] = []
        self.links: list[dict] = []
        self._link_stack: list[dict] = []
        self.buttons: list[dict] = []
        self._button_stack: list[dict] = []
        self.autoplay_media = 0
        self.first_link_href: str | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "html":
            self.html_lang = a.get("lang")
        elif tag == "title":
            self._in_title = True
        elif tag == "label" and a.get("for"):
            self.label_for.add(a["for"])
        elif tag in FORM_CONTROLS:
            if not (tag == "input" and a.get("type") in NON_LABELLED_INPUTS):
                self.controls.append(a | {"_tag": tag})
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.headings.append(int(tag[1]))
        elif tag == "img":
            self.imgs.append(a)
        elif tag == "svg":
            self.svgs.append(a)
        elif tag in {"audio", "video"} and "autoplay" in a:
            self.autoplay_media += 1
        elif tag == "a" and "href" in a:
            if self.first_link_href is None:
                self.first_link_href = a["href"]
            entry = {"href": a["href"], "text": "", "aria-label": a.get("aria-label")}
            self.links.append(entry)
            self._link_stack.append(entry)
        elif tag == "button":
            entry = {"text": "", "aria-label": a.get("aria-label")}
            self.buttons.append(entry)
            self._button_stack.append(entry)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._link_stack:
            self._link_stack.pop()
        elif tag == "button" and self._button_stack:
            self._button_stack.pop()

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        for entry in self._link_stack + self._button_stack:
            entry["text"] += data


def check_html(html: str, *, fragment: bool = False) -> list[str]:
    """Retorna uma lista de problemas encontrados (vazia = passou)."""
    p = _Collector()
    p.feed(html)
    problems: list[str] = []

    if not fragment:
        if p.html_lang != "pt-BR":
            problems.append("3.1.1: <html> sem lang='pt-BR'")
        if not p.title.strip():
            problems.append("2.4.2: página sem <title>")
        if p.headings.count(1) != 1:
            problems.append(f"1.3.1: esperado exatamente um <h1>, encontrado {p.headings.count(1)}")
        if p.first_link_href != "#conteudo":
            problems.append("2.4.1: o primeiro link deve pular para o conteúdo (#conteudo)")

    dupes = [i for i, n in Counter(p.ids).items() if n > 1]
    if dupes:
        problems.append(f"4.1.1: ids duplicados: {dupes}")

    for c in p.controls:
        labelled = c.get("id") in p.label_for or c.get("aria-label") or c.get("aria-labelledby")
        if not labelled:
            problems.append(f"1.3.1/4.1.2: campo sem rótulo: {c.get('_tag')} id={c.get('id')!r}")

    for prev, cur in zip(p.headings, p.headings[1:]):
        if cur > prev + 1:
            problems.append(f"1.3.1: salto de nível de título h{prev} → h{cur}")

    for img in p.imgs:
        if "alt" not in img:
            problems.append(f"1.1.1: imagem sem alt: {img.get('src')}")
    for svg in p.svgs:
        if svg.get("aria-hidden") != "true" and not (svg.get("role") == "img" and svg.get("aria-label")):
            problems.append("1.1.1: svg informativo sem nome (ou decorativo sem aria-hidden)")

    for link in p.links:
        name = (link["aria-label"] or link["text"]).strip()
        if not name:
            problems.append(f"2.4.4: link sem texto: {link['href']}")
        elif name.lower() in {"clique aqui", "aqui", "saiba mais", "leia mais"}:
            problems.append(f"2.4.4: texto de link genérico: {name!r}")
    for b in p.buttons:
        if not (b["aria-label"] or b["text"]).strip():
            problems.append("4.1.2: botão sem nome")
        # 2.5.3: se houver aria-label, ele deve conter o texto visível.
        if b["aria-label"] and b["text"].strip() and b["text"].strip().lower() not in b["aria-label"].lower():
            problems.append(f"2.5.3: nome acessível {b['aria-label']!r} não contém o texto visível {b['text'].strip()!r}")

    if p.autoplay_media:
        problems.append("1.4.2: mídia com autoplay no HTML")
    return problems
