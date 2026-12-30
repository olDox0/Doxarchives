# src/houses/thoth_engine/token_analyzer.py
# -*- coding: utf-8 -*-
"""
Token Compression Analyzer — Inspirado no Hermes HBC5/HBC6.
Analisa padrões repetitivos para criar dicionário de tokens.
"""
import click
import sqlite3
import zstandard as zstd
from pathlib import Path
from collections import Counter
import re
from utils.doxcolors import Fore, Style

@click.command()
@click.option('--db', default='data/thoth_compact.db', help='Banco de dados.')
@click.option('--samples', default=5000, help='Número de amostras.')
def analyze(db, samples):
    """🔬 [TOKEN-ANALYZER] Analisa padrões para compressão por tokens."""
    
    db_path = Path(db)
    if not db_path.exists():
        click.echo(f"{Fore.RED}❌ Banco não encontrado: {db}{Style.RESET_ALL}")
        return
    
    # Carrega dicionário Zstd
    dict_path = Path('data/thoth_dictionary.zdict')
    if dict_path.exists():
        with open(dict_path, 'rb') as f:
            zstd_dict = zstd.ZstdCompressionDict(f.read())
        dctx = zstd.ZstdDecompressor(dict_data=zstd_dict)
        click.echo(f"{Fore.GREEN}✅ Dicionário Zstd carregado{Style.RESET_ALL}")
    else:
        dctx = zstd.ZstdDecompressor()
        click.echo(f"{Fore.YELLOW}⚠️  Sem dicionário Zstd, usando padrão{Style.RESET_ALL}")
    
    conn = sqlite3.connect(str(db_path))
    
    click.echo(f"\n{Fore.CYAN}🔬 Analisando {samples} artigos...{Style.RESET_ALL}\n")
    
    cursor = conn.execute(f"""
        SELECT id, title, compressed_content 
        FROM articles 
        ORDER BY RANDOM() 
        LIMIT {samples}
    """)
    
    # Coleta padrões
    html_tags = Counter()
    common_phrases = Counter()
    wiki_templates = Counter()
    total_chars = 0
    
    for row in cursor:
        doc_id, title, compressed = row
        try:
            text = dctx.decompress(compressed).decode('utf-8', errors='ignore')
            total_chars += len(text)
            
            # 1. Tags HTML
            tags = re.findall(r'<[a-zA-Z][^>]*>', text)
            html_tags.update(tags)
            
            # 2. Frases comuns (20-60 chars)
            phrases = re.findall(r'[A-ZÁÉÍÓÚÂÊÔÃÕa-záéíóúâêôãõ][^.!?]{20,60}[.!?]', text)
            common_phrases.update(phrases[:50])
            
            # 3. Templates Wikipedia
            templates = re.findall(r'\{\{[^}]{5,50}\}\}', text)
            wiki_templates.update(templates)
            
        except Exception:
            continue
    
    conn.close()
    
    # Relatório
    click.echo(f"{'='*70}")
    click.echo(f"{Fore.YELLOW}📊 ANÁLISE DE PADRÕES ({samples} artigos, {total_chars:,} chars){Style.RESET_ALL}")
    click.echo(f"{'='*70}\n")
    
    click.echo(f"{Fore.CYAN}🏷️  TOP 25 TAGS HTML:{Style.RESET_ALL}")
    for tag, count in html_tags.most_common(25):
        click.echo(f"  {Fore.GREEN}{count:6d}x{Style.RESET_ALL}  {tag[:60]}")
    
    click.echo(f"\n{Fore.CYAN}📝 TOP 20 FRASES COMUNS:{Style.RESET_ALL}")
    for phrase, count in common_phrases.most_common(20):
        click.echo(f"  {Fore.GREEN}{count:4d}x{Style.RESET_ALL}  {phrase[:65]}")
    
    click.echo(f"\n{Fore.CYAN}🔧 TOP 20 TEMPLATES WIKIPEDIA:{Style.RESET_ALL}")
    for template, count in wiki_templates.most_common(20):
        click.echo(f"  {Fore.GREEN}{count:4d}x{Style.RESET_ALL}  {template[:65]}")
    
    # Calcula potencial de compressão
    high_freq_tags = [(t, c) for t, c in html_tags.items() if c > 100]
    high_freq_phrases = [(p, c) for p, c in common_phrases.items() if c > 50]
    high_freq_templates = [(t, c) for t, c in wiki_templates.items() if c > 30]
    
    tag_chars = sum(len(t) * c for t, c in high_freq_tags)
    phrase_chars = sum(len(p) * c for p, c in high_freq_phrases)
    template_chars = sum(len(t) * c for t, c in high_freq_templates)
    
    tokenizable_chars = tag_chars + phrase_chars + template_chars
    token_count = len(high_freq_tags) + len(high_freq_phrases) + len(high_freq_templates)
    
    click.echo(f"\n{'='*70}")
    click.echo(f"{Fore.YELLOW}💡 POTENCIAL DE TOKENIZAÇÃO:{Style.RESET_ALL}")
    click.echo(f"{'='*70}\n")
    
    click.echo(f"  Tags HTML (>100 ocorrências):      {len(high_freq_tags):4d} tokens | {tag_chars:>10,} chars")
    click.echo(f"  Frases comuns (>50 ocorrências):   {len(high_freq_phrases):4d} tokens | {phrase_chars:>10,} chars")
    click.echo(f"  Templates Wiki (>30 ocorrências):  {len(high_freq_templates):4d} tokens | {template_chars:>10,} chars")
    click.echo(f"  {'─'*66}")
    click.echo(f"  {Fore.GREEN}TOTAL TOKENIZÁVEL:{Style.RESET_ALL}                  {token_count:4d} tokens | {tokenizable_chars:>10,} chars")
    
    # Economia estimada
    # Se cada token usa 2 bytes (uint16), a economia é:
    saved_chars = tokenizable_chars - (token_count * 2)
    savings_pct = (saved_chars / total_chars * 100) if total_chars > 0 else 0
    
    click.echo(f"\n  {Fore.CYAN}📊 Economia estimada:{Style.RESET_ALL}")
    click.echo(f"     Substituindo padrões por tokens de 2 bytes:")
    click.echo(f"     {Fore.GREEN}Economia: ~{saved_chars:,} chars ({savings_pct:.1f}% do total){Style.RESET_ALL}")
    click.echo(f"     {Fore.CYAN}Tamanho estimado do dicionário: ~{token_count * 50:,} bytes{Style.RESET_ALL}")
    
    click.echo(f"\n{Fore.YELLOW}🚀 PRÓXIMOS PASSOS:{Style.RESET_ALL}")
    click.echo(f"  1. Criar dicionário de tokens (token_dict.json)")
    click.echo(f"  2. Implementar TokenCompressor (substitui padrões por tokens)")
    click.echo(f"  3. Reconstruir banco com compressão híbrida (Zstd + Tokens)")
    click.echo(f"  4. FTS5 com content='' para não duplicar dados")

if __name__ == '__main__':
    analyze()