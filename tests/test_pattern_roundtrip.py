# -*- coding: utf-8 -*-
"""O que sai do banco tem de ser igual ao que entrou, seja qual for o site."""
import pytest

from src.houses.thoth_engine.pattern_store import PatternStore, _align

HEAD = '<!DOCTYPE html>\n<html class="wiki" lang="pt"><head><meta charset="UTF-8"><title>'


def wiki(title):
    return (f'{HEAD}{title}</title><style>a{{}}</style></head><body>'
            f'<p>{title} texto</p><footer>Wikipédia</footer></body></html>')


@pytest.fixture(scope="module")
def store():
    s = PatternStore()
    s._discover_template([_align(wiki(t))[1] for t in ("Agua", "Fogo")])  # como no uso real
    return s


@pytest.mark.parametrize("page", [
    wiki("Terra"),                                                    # segue o modelo
    '<!DOCTYPE html>\n<html><head><title>Loops</title></head><body><div>resposta</div></body></html>',
    '<!DOCTYPE html>\n<html><head></head><body>sem título</body></html>',
    f'{HEAD}Ar</title><body>começo igual, resto diferente</body></html>',
    '<p>fragmento curto</p>',
], ids=["wiki", "outro-site", "sem-titulo", "so-o-comeco-igual", "fragmento"])
def test_roundtrip(store, page):
    assert store.decode(store.encode(page)) == page


def test_template_still_used_for_matching_pages(store):
    page = wiki("Terra")
    assert len(store.encode(page)) < len(page.encode("utf-8"))
