# thirdparty/installer.py
# -*- coding: utf-8 -*-
"""
Thoth Thirdparty Installer v3.0 — Gestor de Binários Externos (Multi-Fallback).
Tenta múltiplas versões do kiwix-tools e fornece fallback automático.
"""
import urllib.request
import zipfile
import shutil
import json
import os
from pathlib import Path

# Múltiplas URLs de fallback (versões conhecidas estáveis)
KIWIX_URLS = [
    "https://github.com/kiwix/kiwix-tools/releases/download/3.7.0/kiwix-tools_windows-x64-3.7.0.zip",
    "https://github.com/kiwix/kiwix-tools/releases/download/3.6.0/kiwix-tools_windows-x64-3.6.0.zip",
    "https://github.com/kiwix/kiwix-tools/releases/download/3.5.0/kiwix-tools_windows-x64-3.5.0.zip",
]

def get_thirdparty_dir() -> Path:
    return Path(__file__).resolve().parent

def _get_latest_kiwix_url() -> str:
    """Consulta a API do GitHub para achar o ZIP do Windows x64 mais recente."""
    api_url = "https://api.github.com/repos/kiwix/kiwix-tools/releases/latest"
    try:
        req = urllib.request.Request(api_url, headers={'User-Agent': 'Thotharchive/1.0'})
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode())
            for asset in data.get('assets', []):
                name = asset['name'].lower()
                if 'win' in name and 'x64' in name and name.endswith('.zip'):
                    return asset['browser_download_url']
    except Exception as e:
        print(f"   ⚠️  API do GitHub falhou: {e}")
    
    # Fallback para URLs conhecidas
    return KIWIX_URLS[0]

def _try_download(url: str, dest: Path) -> bool:
    """Tenta baixar de uma URL específica."""
    try:
        print(f"   📥 Tentando: {url}")
        urllib.request.urlretrieve(url, dest)
        return True
    except Exception as e:
        print(f"   ❌ Falhou: {e}")
        return False

def install_kiwix_tools(force: bool = False) -> bool:
    """Baixa e extrai o kiwix-tools na pasta thirdparty/."""
    thirdparty_dir = get_thirdparty_dir()
    kiwix_dir = thirdparty_dir / "kiwix-tools"
    zimdump_exe = kiwix_dir / "zimdump.exe"
    
    if zimdump_exe.exists() and not force:
        print(f"✅ [THIRDPTY] kiwix-tools já está instalado em: {kiwix_dir}")
        return True
    
    zip_path = thirdparty_dir / "kiwix-tools.zip"
    
    # Tenta a API do GitHub primeiro
    print(f"📦 [THIRDPTY] Consultando API do GitHub...")
    primary_url = _get_latest_kiwix_url()
    
    # Tenta todas as URLs conhecidas
    urls_to_try = [primary_url] + [u for u in KIWIX_URLS if u != primary_url]
    
    downloaded = False
    for url in urls_to_try:
        if _try_download(url, zip_path):
            downloaded = True
            break
    
    if not downloaded:
        print(f"\n❌ [THIRDPTY] Todas as URLs falharam.")
        print(f"⚠️  [MANUAL] Baixe manualmente em: https://github.com/kiwix/kiwix-tools/releases")
        print(f"   Extraia o conteúdo para: {kiwix_dir}")
        return False
    
    print(f"📂 [THIRDPTY] Extraindo binários...")
    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(thirdparty_dir)
        
        # Procura a pasta extraída
        extracted_folder = next(thirdparty_dir.glob("kiwix-tools_*"), None)
        if extracted_folder and extracted_folder.is_dir():
            if kiwix_dir.exists():
                shutil.rmtree(kiwix_dir)
            extracted_folder.rename(kiwix_dir)
        
        if zip_path.exists():
            zip_path.unlink()
        
        if zimdump_exe.exists():
            print(f"✅ [THIRDPTY] kiwix-tools instalado com sucesso!")
            return True
        else:
            print(f"❌ [THIRDPTY] zimdump.exe não encontrado após extração.")
            return False
    except Exception as e:
        print(f"❌ [THIRDPTY] Erro ao extrair: {e}")
        return False

if __name__ == "__main__":
    install_kiwix_tools()