# -*- coding: utf-8 -*-
# tools/io_utils.py
import os
import sys

def safe_encode(text):
    """Garante normalização UTF-8 sem BOM (PASC 6.3)."""
    if not isinstance(text, str):
        return text
    return text.encode('utf-8', errors='ignore')

def safe_decode(binary_data):
    """Decodifica com fallback para evitar quebras em dados corrompidos."""
    if not binary_data:
        return ""
    return binary_data.decode('utf-8', errors='ignore')

def get_project_root():
    """Retorna o caminho absoluto da raiz do projeto."""
    return os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

def ensure_dir(path):
    """Cria diretórios de forma segura."""
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)