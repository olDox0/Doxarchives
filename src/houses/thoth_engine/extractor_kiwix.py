# src/houses/thoth_engine/extractor_kiwix.py
# -*- coding: utf-8 -*-
"""
KiwixExtractor — Extração de ZIM usando kiwix-tools (zimdump).
Delega o parsing para a ferramenta oficial, focando em performance.
Compliance: PASC 6.4 (Well-Processing), PASC 8.17 (Protected Architecture).
"""
import subprocess
import tempfile
import shutil
import os
import re
from pathlib import Path
from utils.doxcolors import Fore, Style

class KiwixExtractor:
    """Extrai artigos do ZIM usando zimdump oficial."""
    
    def __init__(self, zim_path: str):
        self.zim_path = Path(zim_path)
        self.temp_dir = None
        
        # 🛡️ Resolução de Path Soberana (Aponta para thirdparty/)
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        self.zimdump_path = project_root / "thirdparty" / "kiwix-tools" / "zimdump.exe"
        
        # Auto-Install se não existir
        if not self.zimdump_path.exists():
            print(f"{Fore.YELLOW}⚠️ [EXTRACTOR] zimdump não encontrado. Acionando instalador...{Style.RESET_ALL}")
            try:
                from thirdparty.installer import install_kiwix_tools
                if not install_kiwix_tools():
                    raise FileNotFoundError("Falha ao instalar kiwix-tools automaticamente.")
            except Exception as e:
                raise FileNotFoundError(f"Erro ao configurar thirdparty: {e}")
    
    def extract_to_temp(self) -> Path:
        """Extrai todos os artigos para uma pasta temporária."""
        self.temp_dir = Path(tempfile.mkdtemp(prefix="thoth_zim_"))
        print(f"{Fore.CYAN}📦 Extraindo ZIM para: {self.temp_dir}{Style.RESET_ALL}")
        
        # zimdump dump --dir=<output> <zim_file>
        cmd = [
            str(self.zimdump_path),
            "dump",
            f"--dir={self.temp_dir}",
            str(self.zim_path)
        ]
        
        print(f"{Fore.YELLOW}⏳ Executando zimdump (pode levar alguns minutos)...{Style.RESET_ALL}")
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='ignore'
        )
        
        if result.returncode != 0:
            self.cleanup()
            raise RuntimeError(f"zimdump falhou:\n{result.stderr}")
        
        print(f"{Fore.GREEN}✅ Extração concluída!{Style.RESET_ALL}")
        return self.temp_dir
    
    def yield_articles(self):
        """Itera sobre os arquivos HTML extraídos (streaming)."""
        if not self.temp_dir:
            self.extract_to_temp()
        
        # Busca todos os arquivos .html recursivamente
        html_files = list(self.temp_dir.rglob("*.html"))
        print(f"{Fore.CYAN}📄 Encontrados {len(html_files)} arquivos HTML{Style.RESET_ALL}")
        
        for html_file in html_files:
            try:
                content = html_file.read_text(encoding='utf-8', errors='ignore')
                
                # Extrai o título do <title> tag
                title_match = re.search(r'<title>(.*?)</title>', content, re.IGNORECASE | re.DOTALL)
                title = title_match.group(1).strip() if title_match else html_file.stem
                
                # Limpa o título (remove tags HTML internas)
                title = re.sub(r'<[^>]+>', '', title)
                
                # Calcula o path relativo
                rel_path = str(html_file.relative_to(self.temp_dir))
                
                yield {
                    'id': hash(rel_path) & 0xFFFFFFFF,  # ID determinístico
                    'path': rel_path,
                    'title': title,
                    'html': content,
                    'size': len(content)
                }
            except Exception as e:
                print(f"{Fore.YELLOW}⚠️  Erro ao ler {html_file.name}: {e}{Style.RESET_ALL}")
                continue
    
    def cleanup(self):
        """Remove a pasta temporária."""
        if self.temp_dir and self.temp_dir.exists():
            print(f"{Fore.CYAN}🧹 Limpando pasta temporária...{Style.RESET_ALL}")
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = None
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.cleanup()