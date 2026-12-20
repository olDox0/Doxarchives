# test_pipeline.py

def main():
    from src.houses.thoth_engine.extractor import ZIMExtractor
    from src.houses.thoth_engine.indexer import HadesIndexer
    from utils.doxcolors import Fore, Style
    print(f"{Fore.CYAN}🚀 Iniciando Pipeline Híbrido Thoth...{Style.RESET_ALL}")

    # Aponte para o ZIM que você copiou
    zim_file = "data/zim/wikipedia_en_chemistry_nopic_2026-04.zim"
    extractor = ZIMExtractor(zim_file)
    indexer = HadesIndexer("data/thoth.db", batch_size=1000)

    count = 0
    for article in extractor.yield_articles():
       if len(article['clean_text'].strip()) > 50:
           indexer.add_article(
               article['path'], 
               article['title'], 
               article['clean_text'], 
               len(article['html'])
           )
           count += 1
           if count % 500 == 0:
               print(f"   ⚡ Processados: {count} artigos...")
               
    indexer.flush_to_hades()
    indexer.optimize()

    print(f"\n{Fore.GREEN}✅ Concluído! {count} artigos indexados no Hades.{Style.RESET_ALL}")


if __name__ == "__main__":
    main()
