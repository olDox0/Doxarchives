# -*- coding: utf-8 -*-
"""Mapeamento de termos de busca para divisões CNAE 2.3 (IBGE/CONCLA)."""

_MAPA = {
    "metalurgia": ("24",),  # Seção C, Divisão 24. Divisão 25 fica fora nesta rodada.
}

TERMOS_ACEITOS = tuple(sorted(_MAPA))


class TermoDesconhecido(Exception):
    """Termo sem mapeamento CNAE."""


def divisoes_para_termo(termo: str) -> tuple:
    chave = termo.strip().lower()
    if chave not in _MAPA:
        raise TermoDesconhecido(
            f"termo '{termo}' não mapeado. Termos aceitos: {', '.join(TERMOS_ACEITOS)}"
        )
    return _MAPA[chave]
