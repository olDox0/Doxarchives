# docs/History/Legacy_Doxarchives.md

# 📜 O Legado do Doxarchives: Lições da Selva do ZIM

## 1. O Problema do ZIM (A Dor Original)
- **O Formato:** O ZIM é denso, comprimido e cheio de HTML inchado.
- **O Gargalo do Python:** O PoC (`Doxarchives`) provou que usar `BeautifulSoup` ou `lxml` em milhões de artigos ZIM causa um gargalo inaceitável de CPU e RAM.
- **A Solução Nativa:** A necessidade de descer para o C/Assembly. O PoC criou o `html_strip.c` e o `nexus_logic.s` para fazer o *strip* de tags e a tokenização direto na memória, sem alocar objetos Python.

## 2. As Cicatrizes de Guerra (O que funcionou e o que falhou)
- **doxaccel.dll / fast_ops.s:** A prova de conceito de que a aceleração nativa via `ctypes` ou Cython é o único caminho para a indexação em tempo real.
- **zim_reader.py:** A descoberta de como o `libzim` lida com os clusters e blobs. O leitor em Python foi lento, mas mapeou a API exata que o C precisará chamar.
- **O Índice Invertido (`inverted.py`):** A tentativa de fazer um índice em Python puro mostrou que o *packing* binário (salvar os *postings* em `postings.bin` e o vocabulário em `vocab.bin`) é essencial para não explodir o disco.

## 3. A Missão do Thotharchive (O que NÃO vamos repetir)
- [ ] Não usar parsers de HTML em Python para o loop principal. O `text_processor.c` assumirá isso.
- [ ] Não indexar artigo por artigo no SQLite. O `HadesIndexer` usará *Batch Insert* e transações diretas no FTS5.
- [ ] Não duplicar o Acervo. O `Thotharchive` consumirá os Bricks nativos já validados.