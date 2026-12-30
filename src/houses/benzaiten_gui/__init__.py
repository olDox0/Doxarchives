# src/houses/benzaiten_gui/__init__.py
# -*- coding: utf-8 -*-
"""
GUI soberana do Thotharchive (camada Benzaiten).
Re-exporta ThothWindow para:  from src.houses.benzaiten_gui import ThothWindow

O motor Doxoade (WebView2) é LAZY — mora dentro de thoth_window e só é
disparado ao instanciar a janela. Importar ESTE pacote não exige o Doxoade,
então o boot dos outros comandos do CLI continua leve.
"""
from .thoth_window import ThothWindow

__all__ = ["ThothWindow"]