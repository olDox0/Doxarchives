# src/houses/thoth_engine/line_dict_debug.py
# -*- coding: utf-8 -*-
"""
Line Dictionary Debug — Análise Controlada de Tokenização.
Mostra EXATAMENTE por que cada linha foi ou não tokenizada.
"""
import json
from pathlib import Path
from typing import Dict, List, Tuple
from utils.doxcolors import Fore, Style


class LineDictDebugger:
    """Sistema de debug para o Line Dictionary."""

    def __init__(self, dict_path: str):
        self.dict_path = Path(dict_path)
        self.encoder: Dict[str, int] = {}
        self.decoder: Dict[int, str] = {}
        self._load_dict()

    def _load_dict(self):
        """Carrega o dicionário."""
        if not self.dict_path.exists():
            raise FileNotFoundError(f"Dicionário não encontrado: {self.dict_path}")
        
        with open(self.dict_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        self.encoder = data.get('encoder', {})
        self.decoder = {int(k): v for k, v in data.get('decoder', {}).items()}
        
        print(f"{Fore.GREEN}✅ Dicionário carregado: {len(self.encoder)} tokens{Style.RESET_ALL}")

    def analyze_article(self, html: str, article_id: int = 0, verbose: bool = True) -> Dict:
        """
        Analisa um artigo linha por linha, mostrando a decisão de tokenização.
        Retorna relatório detalhado.
        """
        lines = html.split('\n')
        
        report = {
            'article_id': article_id,
            'total_lines': len(lines),
            'tokenized_lines': 0,
            'kept_lines': 0,
            'skipped_lines': 0,  # Linha muito pequena para tokenizar
            'bytes_original': 0,
            'bytes_encoded': 0,
            'bytes_saved': 0,
            'line_decisions': []
        }

        if verbose:
            print(f"\n{Fore.CYAN}{'═' * 80}{Style.RESET_ALL}")
            print(f"{Fore.WHITE}🔍 ANÁLISE CONTROLADA — Article {article_id}{Style.RESET_ALL}")
            print(f"{Fore.CYAN}{'═' * 80}{Style.RESET_ALL}")
            print(f"\n{Fore.YELLOW}📊 RESUMO POR LINHA:{Style.RESET_ALL}")
            print(f"   {'#':<4} {'Decisão':<12} {'Original':>10} {'Encoded':>10} {'Ganho':>8}  {'Linha (truncada)'}")
            print(f"   {'-' * 75}")

        for i, line in enumerate(lines, 1):
            line_bytes = len(line.encode('utf-8'))
            report['bytes_original'] += line_bytes
            
            if line in self.encoder:
                token_id = self.encoder[line]
                placeholder = f"{{TOKEN:{token_id:05X}}}"
                placeholder_bytes = len(placeholder.encode('utf-8'))
                
                # Filtro de custo-benefício
                if line_bytes > placeholder_bytes + 2:
                    # TOKENIZADO
                    decision = "TOKENIZED"
                    encoded = placeholder
                    gain = line_bytes - placeholder_bytes
                    report['tokenized_lines'] += 1
                    report['bytes_encoded'] += placeholder_bytes
                    report['bytes_saved'] += gain
                    color = Fore.GREEN
                else:
                    # SKIP (muito pequeno)
                    decision = "SKIP_SMALL"
                    encoded = line
                    gain = 0
                    report['skipped_lines'] += 1
                    report['bytes_encoded'] += line_bytes
                    color = Fore.YELLOW
            else:
                # KEPT (não está no dicionário)
                decision = "KEPT"
                encoded = line
                gain = 0
                report['kept_lines'] += 1
                report['bytes_encoded'] += line_bytes
                color = Fore.WHITE

            report['line_decisions'].append({
                'line_number': i,
                'decision': decision,
                'original_bytes': line_bytes,
                'encoded_bytes': len(encoded.encode('utf-8')),
                'gain': gain,
                'line_preview': line[:60]
            })

            if verbose and i <= 20:  # Mostra primeiras 20 linhas
                truncated = line[:50].replace('\n', ' ')
                print(f"   {color}{i:<4} {decision:<12} {line_bytes:>10}B {len(encoded.encode('utf-8')):>10}B "
                      f"{gain:>+8}B  {truncated}{Style.RESET_ALL}")

        if verbose and len(lines) > 20:
            print(f"   ... (mostrando apenas as primeiras 20 de {len(lines)} linhas)")

        # Estatísticas finais
        if verbose:
            print(f"\n{Fore.CYAN}{'═' * 80}{Style.RESET_ALL}")
            print(f"{Fore.WHITE}📊 ESTATÍSTICAS FINAIS:{Style.RESET_ALL}")
            print(f"{Fore.CYAN}{'═' * 80}{Style.RESET_ALL}")
            print(f"   📝 Total de linhas       : {report['total_lines']}")
            print(f"   {Fore.GREEN}✅ Tokenizadas         : {report['tokenized_lines']}{Style.RESET_ALL}")
            print(f"   {Fore.YELLOW}⚠️  Skip (muito pequenas): {report['skipped_lines']}{Style.RESET_ALL}")
            print(f"   {Fore.WHITE}📄 Mantidas (não no dict): {report['kept_lines']}{Style.RESET_ALL}")
            print(f"\n   💾 Bytes originais       : {report['bytes_original']:,}")
            print(f"   💾 Bytes codificados     : {report['bytes_encoded']:,}")
            print(f"   {Fore.GREEN}💰 Bytes economizados    : {report['bytes_saved']:,} "
                  f"({report['bytes_saved']/report['bytes_original']*100:.1f}%){Style.RESET_ALL}")

            # Análise de linhas mantidas (não tokenizadas)
            if report['kept_lines'] > 0:
                print(f"\n{Fore.YELLOW}🔍 AMOSTRA DE LINHAS NÃO TOKENIZADAS (primeiras 10):{Style.RESET_ALL}")
                kept_samples = [d for d in report['line_decisions'] if d['decision'] == 'KEPT'][:10]
                for sample in kept_samples:
                    print(f"   • [{sample['line_number']}] {sample['original_bytes']}B: {sample['line_preview']}")

            # Análise de linhas skip (muito pequenas)
            if report['skipped_lines'] > 0:
                print(f"\n{Fore.YELLOW}🔍 AMOSTRA DE LINHAS SKIP (muito pequenas, primeiras 10):{Style.RESET_ALL}")
                skip_samples = [d for d in report['line_decisions'] if d['decision'] == 'SKIP_SMALL'][:10]
                for sample in skip_samples:
                    print(f"   • [{sample['line_number']}] {sample['original_bytes']}B: {sample['line_preview']}")

        return report

    def test_roundtrip(self, html: str) -> bool:
        """Testa se o round-trip funciona (encode → decode = original)."""
        lines = html.split('\n')
        encoded_lines = []
        
        for line in lines:
            if line in self.encoder:
                token_id = self.encoder[line]
                placeholder = f"{{TOKEN:{token_id:05X}}}"
                line_bytes = len(line.encode('utf-8'))
                placeholder_bytes = len(placeholder.encode('utf-8'))
                
                if line_bytes > placeholder_bytes + 2:
                    encoded_lines.append(placeholder)
                else:
                    encoded_lines.append(line)
            else:
                encoded_lines.append(line)
        
        encoded = '\n'.join(encoded_lines)
        
        # Decode
        import re
        def replace_token(match):
            token_id = int(match.group(1), 16)
            return self.decoder.get(token_id, match.group(0))
        
        decoded = re.sub(r'\{TOKEN:([0-9A-F]{4,5})\}', replace_token, encoded)
        
        return decoded == html