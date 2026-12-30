# debug_zstd_forensic.py
# -*- coding: utf-8 -*-
"""
Diagnóstico Forense do Zstd Puro (v2 - Blitz Patch)
Correção: Contabiliza corretamente os sucessos COM dicionário.
"""
import sqlite3
import zstandard as zstd
from pathlib import Path
from utils.doxcolors import Fore, Style

def forensic_analysis():
    import argparse
    parser = argparse.ArgumentParser(description="Diagnóstico Forense do Zstd Puro")
    parser.add_argument('--db', default='data/thoth_zstd_v8.db', help='Caminho do banco de dados')
    parser.add_argument('--dict', default='data/dicts/wikipedia_pt_computer_maxi_2026-01.zdict', help='Caminho do dicionário')
    args = parser.parse_args()

    db_path = Path(args.db)
    dict_path = Path(args.dict)

    if not db_path.exists():
        print(f"{Fore.RED}❌ Banco não encontrado: {db_path}{Style.RESET_ALL}")
        return

    print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}🔬 DIAGNÓSTICO FORENSE — Zstd Puro (v2){Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}\n")

    print(f"{Fore.YELLOW}1️⃣  VERIFICAÇÃO DO DICIONÁRIO:{Style.RESET_ALL}")
    dctx_with_dict = None
    if dict_path.exists():
        print(f"   {Fore.GREEN}✅ Dicionário encontrado: {dict_path.name}{Style.RESET_ALL}")
        print(f"   📦 Tamanho: {dict_path.stat().st_size / 1024:.1f} KB")
        try:
            with open(dict_path, 'rb') as f:
                dict_data = zstd.ZstdCompressionDict(f.read())
            print(f"   {Fore.GREEN}✅ Dicionário carregado com sucesso{Style.RESET_ALL}")
            dctx_with_dict = zstd.ZstdDecompressor(dict_data=dict_data)
        except Exception as e:
            print(f"   {Fore.RED}❌ Erro ao carregar dicionário: {e}{Style.RESET_ALL}")
    else:
        print(f"   {Fore.RED}❌ Dicionário não encontrado: {dict_path}{Style.RESET_ALL}")

    dctx_no_dict = zstd.ZstdDecompressor()

    print(f"\n{Fore.YELLOW}2️⃣  LEITURA DO BANCO:{Style.RESET_ALL}")
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cursor = conn.execute(
        "SELECT id, path, title, compressed_content, raw_size FROM articles ORDER BY RANDOM() LIMIT 5"
    )
    articles = cursor.fetchall()
    print(f"   {Fore.GREEN}✅ {len(articles)} artigos lidos do banco{Style.RESET_ALL}")

    print(f"\n{Fore.YELLOW}3️⃣  TESTE DE DESCOMPRESSÃO:{Style.RESET_ALL}\n")
    
    success_count = 0
    for i, row in enumerate(articles, 1):
        print(f"{Fore.CYAN}[Artigo {i}] ID: {row['id']} | Título: {row['title']}{Style.RESET_ALL}")
        print(f"   📊 Metadata:")
        print(f"      • Path: {row['path']}")
        print(f"      • Raw size (metadata): {row['raw_size']:,} bytes")
        print(f"      • Compressed size: {len(row['compressed_content']):,} bytes")
        
        compressed = row['compressed_content']
        if len(compressed) < 4:
            print(f"   {Fore.RED}❌ Dados muito pequenos ({len(compressed)} bytes){Style.RESET_ALL}")
            continue

        magic = compressed[:4]
        if magic != b'\x28\xb5\x2f\xfd':
            print(f"   {Fore.RED}❌ Magic bytes inválidos! Não é Zstd.{Style.RESET_ALL}")
            continue

        # O teste "SEM dicionário" VAI FALHAR se os dados foram comprimidos COM dicionário.
        # Isso é um comportamento esperado, não um erro.
        print(f"\n🧪 Teste SEM dicionário (Esperado: Falha se dict foi usado):")
        try:
            decompressed = dctx_no_dict.decompress(compressed)
            print(f"      {Fore.YELLOW}⚠️ Descomprimiu sem dict (dados não usaram dict){Style.RESET_ALL}")
        except Exception as e:
            print(f"      {Fore.CYAN}ℹ️ Falha esperada: Dictionary mismatch{Style.RESET_ALL}")

        # O teste "COM dicionário" é o que REALMENTE importa para validar o round-trip.
        if dctx_with_dict:
            print(f"\n🧪 Teste COM dicionário (Validação Real):")
            try:
                decompressed = dctx_with_dict.decompress(compressed)
                print(f"      {Fore.GREEN}✅ Sucesso! Descomprimiu para {len(decompressed):,} bytes{Style.RESET_ALL}")
                
                if row['raw_size'] == len(decompressed):
                    print(f"      {Fore.GREEN}✅ Tamanho corresponde ao metadata{Style.RESET_ALL}")
                else:
                    print(f"      {Fore.YELLOW}⚠️ MISMATCH: metadata={row['raw_size']} descomprimido={len(decompressed)}{Style.RESET_ALL}")
                
                try:
                    text = decompressed.decode('utf-8')
                    print(f"      {Fore.GREEN}✅ UTF-8 válido{Style.RESET_ALL}")
                    print(f"      📝 Preview: {text[:100].replace(chr(10), ' ')}...")
                    
                    # 🔥 BLITZ PATCH: Incrementa o contador APENAS quando a descompressão real (COM dict) funciona
                    success_count += 1 
                except UnicodeDecodeError as e:
                    print(f"      {Fore.RED}❌ UTF-8 inválido: {e}{Style.RESET_ALL}")
            except Exception as e:
                print(f"      {Fore.RED}❌ Falha na descompressão com dict: {e}{Style.RESET_ALL}")
        else:
            print(f"\n   {Fore.YELLOW}⚠️ Dicionário não disponível para teste completo.{Style.RESET_ALL}")
        print("-" * 60)

    conn.close()

    print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}📊 RESUMO DO DIAGNÓSTICO{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}\n")
    print(f"   Artigos testados: {len(articles)}")
    print(f"   {Fore.GREEN}Descompressão bem-sucedida (COM dict): {success_count}/{len(articles)}{Style.RESET_ALL}")

    if success_count == len(articles):
        print(f"\n{Fore.GREEN}🏆 DIAGNÓSTICO: O MOTOR HADES ESTÁ 100% OPERACIONAL E ÍNTEGRO!{Style.RESET_ALL}")
        print(f"   A estratégia Zstd Puro + Dicionário Vetorizado está funcionando perfeitamente.")
    elif success_count > 0:
        print(f"\n{Fore.YELLOW}⚠️ DIAGNÓSTICO: Descompressão parcial. Verificar artigos corrompidos.{Style.RESET_ALL}")
    else:
        print(f"\n{Fore.RED}🚨 DIAGNÓSTICO: TODOS OS ARTIGOS FALHARAM NA DESCOMPRESSÃO COM DICIONÁRIO.{Style.RESET_ALL}")

if __name__ == "__main__":
    forensic_analysis()