from src.houses.thoth_engine.searcher import NexusSearcher
s = NexusSearcher('data/thoth_chem.db', 'data/dicts/wikipedia_en_chemistry_maxi_2026-07.zdict')
results = s.search('oxidation', limit=3)
for r in results:
    print(f"[{r['id']}] {r['title']}")
    print(f"    {r['snippet'][:100]}...")
s.close()