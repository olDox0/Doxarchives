# -*- coding: utf-8 -*-
import pytest

from src.houses.geo_cruzamento import termos


def test_metalurgia_mapeia_para_divisao_24():
    assert termos.divisoes_para_termo("metalurgia") == ("24",)


def test_termo_desconhecido_levanta_erro():
    with pytest.raises(termos.TermoDesconhecido) as e:
        termos.divisoes_para_termo("siderurgia")
    assert "metalurgia" in str(e.value)
