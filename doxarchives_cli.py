# -*- coding: utf-8 -*-
# doxarchives_cli.py

import sys
import os
import click
import zlib
from pathlib import Path

# --- BOOTSTRAP DE CAMINHOS ---
# Garante que as pastas 'engine' e 'utils' locais sejam prioridade
root_path = Path(__file__).resolve().parent
if str(root_path) not in sys.path:
    sys.path.insert(0, str(root_path))

from utils.telemetry import ExecutionLogger
from utils.doxcolors import Fore, Style
from engine.processor.native_helper import accel

# ---------------------------------------------------------------------------
# GRUPO RAIZ
# ---------------------------------------------------------------------------

@click.group()
def cli():
    """Doxarchive — Engine de Conhecimento Nexus (Standalone)."""
    pass

# ---------------------------------------------------------------------------
# COMANDO: INDEX
# ---------------------------------------------------------------------------

@cli.command()
@click.argument('zim_path', type=click.Path(exists=True))
@click.option('--batch', default=1000, help='Tamanho do lote de processamento.')
def index(zim_path, batch):
    """[INDEXER] Processa ZIM para a base de conhecimento local."""
    # A telemetria sela o log no SQLite interno do projeto (Osíris)
    with ExecutionLogger('Indexação', zim_path, {'batch': batch}) as logger:
        from engine.indexer.pipeline import DataPipeline
        
        print(f"{Fore.PRIMARY}🚀 Doxarchive | Iniciando Pipeline de Dados")
        print(f"{Fore.STABLE}📍 Fonte: {zim_path}")
        
        dp = DataPipeline(commit_batch=batch)
        dp.run(zim_path)

# ---------------------------------------------------------------------------
# COMANDO: SEARCH
# ---------------------------------------------------------------------------

def decode_varint(f):
    """Lê um varint de um stream de arquivo."""
    res = 0
    shift = 0
    while True:
        b = f.read(1)
        if not b: return None
        byte = ord(b)
        res |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            break
        shift += 7
    return res

def get_doc_ids(term_str, vocab_path, postings_path):
    """Busca binária com Range Scan para capturar variações de prefixo."""
    import struct, ctypes
    from engine.processor.native_helper import accel
    
    term = term_str.lower().strip().encode('utf-8')
    entry_size = 40 # 32 bytes (termo) + 4 (offset) + 4 (tamanho)
    if not vocab_path.exists(): return {}
    
    num_entries = vocab_path.stat().st_size // entry_size
    ids = {} # doc_id -> frequency

    with open(vocab_path, "rb") as f_voc:
        low, high = 0, num_entries - 1
        first_match = -1
        
        # 1. Busca Binária pelo PRIMEIRO match da faixa
        while low <= high:
            mid = (low + high) // 2
            f_voc.seek(mid * entry_size)
            v_term = struct.unpack("<32s", f_voc.read(32))[0].strip(b'\x00')
            
            if v_term.startswith(term):
                first_match = mid
                high = mid - 1 # Continua buscando à esquerda para achar o início real
            elif v_term < term: 
                low = mid + 1
            else: 
                high = mid - 1

        if first_match == -1: return {}

        # 2. Scan Forward para coletar todas as variações (ex: python, python3, pythonic)
        f_voc.seek(first_match * entry_size)
        with open(postings_path, "rb") as f_pst:
            for i in range(first_match, num_entries):
                raw_entry = f_voc.read(entry_size)
                if not raw_entry: break
                
                v_term, v_off, v_cnt = struct.unpack("<32sII", raw_entry)
                v_term = v_term.strip(b'\x00')
                
                if not v_term.startswith(term): break # Fim da faixa de prefixo
                
                # 3. Extração dos IDs via Kernel Assembly
                f_pst.seek(v_off)
                compressed_data = f_pst.read(v_cnt)
                
                ptr, current_id = 0, 0
                while ptr < len(compressed_data):
                    width = compressed_data[ptr]
                    ptr += 1
                    # Buffer de 8 inteiros para o Assembly
                    out_buffer = (ctypes.c_uint32 * 8)()
                    bytes_needed = (width * 8 + 7) // 8
                    
                    # Chamada ao Kernel Assembly (Descompactação V8)
                    accel.lib.fast_unpack8_native(compressed_data[ptr:ptr+bytes_needed], out_buffer, width)
                    
                    for val in out_buffer:
                        if val == 0 and current_id > 0: break # Padding
                        current_id += val
                        # Cada variação encontrada conta pontos para o ranking
                        ids[current_id] = ids.get(current_id, 0) + 1
                    
                    ptr += bytes_needed
    return ids

def create_elegant_snippet(body, query_terms):
    """Filtra ruído e centraliza o snippet no termo mais relevante."""
    # 1. Filtro de Ruído: Remove frases que parecem CSS ou metadados
    lines = body.split('.')
    clean_lines = []
    for line in lines:
        # Heurística: Se tem '{' ou muito código, ignora
        if '{' in line or '.mw-' in line or 'padding:' in line: continue
        if len(line.strip()) < 10: continue
        clean_lines.append(line.strip())
    
    clean_body = ". ".join(clean_lines)
    
    # 2. Localização: Encontra a primeira ocorrência de qualquer termo da query
    lower_body = clean_body.lower()
    best_idx = 0
    for term in query_terms:
        idx = lower_body.find(term.lower())
        if idx != -1:
            best_idx = idx
            break
            
    # 3. Janela de Visualização (Elegância)
    start = max(0, best_idx - 100)
    end = min(len(clean_body), start + 450)
    snippet = clean_body[start:end]
    
    # 4. Highlight Nexus
    for term in query_terms:
        import re
        insensitive_term = re.compile(re.escape(term), re.IGNORECASE)
        snippet = insensitive_term.sub(f"{Fore.YELLOW}{Style.BRIGHT}\\g<0>{Style.RESET_ALL}{Fore.WHITE}", snippet)
        
    return f"...{snippet}..."

def create_elegant_snippet(body, query_terms):
    """Limpeza profunda de ruído e centralização inteligente."""
    import re
    # 1. Filtro Anti-CSS Agressivo: remove blocos que contenham seletores comuns
    # Remove qualquer coisa que pareça CSS ou metadado técnico da Wiki
    body = re.sub(r'(\.mw-parser-output|\{).*?\}', '', body, flags=re.DOTALL)
    body = re.sub(r'(\/\*|@media|table\.).*?\*\/', '', body, flags=re.DOTALL)
    
    # 2. Normalização de parágrafos
    text = " ".join(body.split())
    
    # 3. Localização: Acha o melhor ponto (onde aparecem mais termos da query)
    lower_text = text.lower()
    best_start = 0
    max_matches = -1
    
    # Janela deslizante simples para achar relevância
    for term in query_terms:
        idx = lower_text.find(term.lower())
        if idx != -1:
            best_start = max(0, idx - 100)
            break

    # 4. Corte de Snippet
    snippet = text[best_start:best_start + 500]
    
    # 5. Highlight Amarelo Gold
    for term in query_terms:
        pattern = re.compile(re.escape(term), re.IGNORECASE)
        snippet = pattern.sub(f"{Fore.YELLOW}{Style.BRIGHT}\\g<0>{Style.RESET_ALL}{Fore.WHITE}", snippet)
        
    return f"...{snippet}..."

@cli.command()
@click.argument('query')
@click.option('--limit', default=5, help='Número de resultados.')
def search(query, limit):
    """[SEARCH] Consulta Nexus (Deep Search + Scored Ranking)."""
    import sqlite3, zstandard as zstd, os
    from pathlib import Path

    base_dir = Path(__file__).resolve().parent
    vocab_path = base_dir / "data" / "index" / "vocab.bin"
    postings_path = base_dir / "data" / "index" / "postings.bin"
    db_path = base_dir / "data" / "knowledge.db"

    with ExecutionLogger('Busca Deep', str(base_dir), {'query': query}):
        query_terms = query.lower().split()
        doc_scores = {} # doc_id -> score
        term_matches = {} # doc_id -> termos_unicos_encontrados

        # Coleta IDs e calcula relevância
        for term in query_terms:
            variant_ids = get_doc_ids(term, vocab_path, postings_path)
            for d_id, freq in variant_ids.items():
                term_matches[d_id] = term_matches.get(d_id, 0) + 1
                doc_scores[d_id] = doc_scores.get(d_id, 0) + freq

        if not doc_scores:
            print(f" [!] Nenhum resultado para '{query}'.")
            return

        # Ranking Final: Prioriza quem tem mais termos da busca (AND-like)
        sorted_ids = sorted(doc_scores.keys(), key=lambda x: (term_matches[x], doc_scores[x]), reverse=True)

        print(f"{Fore.SUCCESS}🔎 Nexus Deep Search: {len(sorted_ids)} resultados encontrados.")

        # Recuperação dos Artigos
        dctx = zstd.ZstdDecompressor()
        conn = sqlite3.connect(db_path)
        target_ids = sorted_ids[:limit]
        placeholders = ', '.join(['?'] * len(target_ids))
        results = conn.execute(f"SELECT id, title, body FROM articles WHERE id IN ({placeholders})", target_ids).fetchall()
        results_map = {r[0]: (r[1], r[2]) for r in results}
        
        for d_id in target_ids:
            if d_id not in results_map: continue
            title, compressed_body = results_map[d_id]
            body = dctx.decompress(compressed_body).decode('utf-8', errors='ignore')
            
            # Highlight do termo
            snippet = body[:500]
            for t in query_terms:
                import re
                p = re.compile(re.escape(t), re.IGNORECASE)
                snippet = p.sub(f"{Fore.YELLOW}{Style.BRIGHT}\\g<0>{Style.RESET_ALL}{Fore.WHITE}", snippet)

            stars = "★" * term_matches[d_id]
            print(f"\n{Fore.PRIMARY}💎 {Style.BRIGHT}{title} {Fore.STABLE}({stars})")
            print(f"{Fore.WHITE}...{snippet}...")
            print(f"{Fore.STABLE}---")
        conn.close()

@cli.command()
@click.argument('query')
@click.option('--limit', default=5,    help='Máximo de fragmentos.')
@click.option('--lang',  default=None, help='Filtrar por linguagem (ex: python, cpp).')
@click.option('--desc',  is_flag=True, help='Exibir descrição do código.')
def code(query, limit, lang, desc):
    """[CODE] Pesquisa por blocos de código (Ranking de Relevância + Filtro ASM)."""
    import sqlite3, zstandard as zstd, os
    from pathlib import Path
    from utils.doxcolors import Fore, Style

    base_dir = Path(__file__).resolve().parent
    db_path = base_dir / "data" / "knowledge.db"
    vocab_path = base_dir / "data" / "index" / "vocab.bin"
    postings_path = base_dir / "data" / "index" / "postings.bin"

    if not vocab_path.exists():
        print(f"{Fore.ERROR}✘ Índice não encontrado.")
        return

    with ExecutionLogger('Busca de Código', str(base_dir), {'query': query}):
        # Normalização Nexus: 'c++' no terminal vira 'cpp' no índice binário
        query_terms = query.lower().replace('c++', 'cpp').split()
        
        # 1. RANKING DE RELEVÂNCIA (Lógica OR Inteligente)
        ranking = {}
        for term in query_terms:
            ids_dict = get_doc_ids(term, vocab_path, postings_path)
            # Garante que tratamos o retorno como dicionário para evitar o erro de 'set'
            if isinstance(ids_dict, dict):
                for d_id, freq in ids_dict.items():
                    # Score: Termos únicos pesam mais (1000) + Frequência local
                    ranking[d_id] = ranking.get(d_id, 0) + 1000 + freq
        
        if not ranking:
            print(f" [!] Nenhum artigo relacionado encontrado para: {query}")
            return
            
        # Ordena: Maior Score primeiro
        sorted_ids = sorted(ranking.keys(), key=lambda x: ranking[x], reverse=True)

        # 2. RECUPERAÇÃO HÍBRIDA (SQLite + Zstd)
        conn = sqlite3.connect(db_path)
        dctx = zstd.ZstdDecompressor()
        
        # Pegamos uma amostra maior para o filtro Code-First
        target_ids = sorted_ids[:limit * 5] 
        marks = ','.join(['?'] * len(target_ids))
        
        # Query expandida para buscar descrição e linguagem
        sql = f"""
            SELECT a.title, s.snippet, s.language, s.description 
            FROM code_snippets s 
            JOIN articles a ON s.article_id = a.id 
            WHERE a.id IN ({marks})
        """
        
        # Se houver filtro de linguagem, injetamos na query
        params = list(target_ids)
        if lang:
            sql += " AND s.language = ?"
            params.append(lang.lower())
        
        results = conn.execute(sql, params).fetchall()

        if not results:
            print(f" [!] Nenhum snippet de código extraído bate com os critérios.")
            return

        print(f"{Fore.SUCCESS}💻 Nexus Code: Analisando {len(results)} candidatos...\n")

        count = 0
        for title, snip_blob, lang_tag, description in results:
            try:
                code_text = dctx.decompress(snip_blob).decode('utf-8', errors='ignore')
                
                # --- FILTRO DE RELEVÂNCIA RELAXADO ---
                # O match pode estar no TÍTULO ou dentro do CÓDIGO
                match_area = (code_text + " " + title).lower()
                if not any(t in match_area for t in query_terms):
                    continue

                count += 1
                
                # Exibição Estética Nexus
                print(f"{Fore.PRIMARY}🛠️  [{lang_tag.upper()}] {Style.BRIGHT}{title}")
                
                if desc and description:
                    print(f"{Fore.STABLE}📝 Contexto: {Fore.WHITE}{description}")
                    
                print(f"{Fore.GREY}┌" + "─" * 65)
                # Mostra o código com cor verde de sucesso
                for line in code_text.splitlines()[:20]:
                    print(f"{Fore.GREY}│ {Fore.SUCCESS}{line}")
                print(f"{Fore.GREY}└" + "─" * 65 + "\n")
                
                if count >= limit: break
            except:
                continue
        
        conn.close()

# ---------------------------------------------------------------------------
# COMANDO: CRAWL (TERCEIRIZADO)
# ---------------------------------------------------------------------------

@cli.command()
@click.argument('query')
def crawl(query):
    """[CRAWLER] Aciona ponte de busca externa especializada."""
    with ExecutionLogger('Crawler Externo', os.getcwd(), {'query': query}) as logger:
        from engine.crawler.bridge import CrawlerBridge
        
        print(f"{Fore.WARNING}🌐 Acionando Ponte de Busca Externa...")
        bridge = CrawlerBridge()
        result = bridge.fetch(query)
        
        # Aqui você implementaria a exibição dos resultados da API
        print(f"{Fore.STABLE}Busca concluída para: {query}")

# ---------------------------------------------------------------------------
# COMANDO: STATS
# ---------------------------------------------------------------------------

@cli.command()
def stats():
    """[STATS] Sumário da saúde do Ecossistema de Dados."""
    import sqlite3, os
    from pathlib import Path
    db_path = Path("data/knowledge.db")
    
    print(f"\n{Fore.PRIMARY}📊 Doxarchive Nexus Status")
    
    if not db_path.exists():
        print(f"{Fore.ERROR}  • Banco de dados offline.")
    else:
        conn = sqlite3.connect(db_path)
        art_count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        # Verificação crucial de snippets
        try:
            snip_count = conn.execute("SELECT COUNT(*) FROM code_snippets").fetchone()[0]
        except:
            snip_count = "Tabela não encontrada"
        conn.close()
        
        size_mb = db_path.stat().st_size / (1024 * 1024)
        print(f"{Fore.SUCCESS}  • Artigos Indexados : {art_count}")
        print(f"{Fore.SUCCESS}  • Snippets de Código: {snip_count}") # <--- Aqui está o veredito
        print(f"{Fore.SUCCESS}  • Tamanho da Base   : {size_mb:.2f} MB")

# ---------------------------------------------------------------------------
# ENTRY POINT
# ---------------------------------------------------------------------------

def main():
    try:
        cli()
    except Exception:
        # Protocolo Lázaro (Rescue) para capturar crashes fatais
        from utils.rescue import activate_protocol
        import traceback
        activate_protocol(traceback.format_exc())
        sys.exit(1)

if __name__ == '__main__':
    main()