# docs/Architecture/CORE_PIPELINE.md
# 🏛️ Thotharchive Core Pipeline (v8.0)

## 1. Visão Geral
O Thotharchive é um motor de conhecimento soberano projetado para extrair, comprimir, indexar e buscar conteúdo de arquivos ZIM (Wikipedia offline) com eficiência extrema e integridade garantida.

## 2. Fluxo de Dados (SAP/Strap Pipeline)
O pipeline opera em 3 estágios assíncronos com *backpressure* (freio) e *pitstops* (sincronização em lotes):
1. **Extração (Poseidon)**: `KiwixExtractor` (zimdump) ou `ZIMExtractor` (parser nativo C/Python). Gera fluxo bruto de artigos (HTML + Metadata).
2. **Processamento (Hefesto/Vulcan)**: `NativeAccelerator` (C via `ctypes`) executa `strip_html` e `fast_tokenize` em alta velocidade, contornando o GIL do Python.
3. **Persistência (Hades)**: `HadesIndexerV8` recebe o texto limpo. Compressão via `ZstdVectorCompressor` (Nível 9 + Dicionário Treinado Específico do ZIM). Inserção em lote no SQLite: Tabela `articles` (BLOB comprimido) + `articles_fts` (FTS5 para busca textual).

## 3. Decisões Arquiteturais Críticas

### 🎯 Por que guardamos o HTML cru comprimido no banco?
- **Motivo**: Preparação para a GUI **Benzaiten** (WebView2). A interface gráfica precisa do HTML original (com tabelas, infoboxes e estrutura) para renderização fiel via CSS.
- **Compromisso**: O terminal (CLI) não precisa disso. Portanto, o `NexusSearcher` faz um *strip* de HTML *on-the-fly* (`re.sub`) apenas no momento da descompressão para busca, gerando *snippets dinâmicos* limpos sem sobrecarregar a RAM.

### 🎯 Por que Zstd Puro + Dicionário (v8) em vez de Compressão Híbrida?
- **Motivo**: Estabilidade e Previsibilidade (Navalha de Occam).
- **Problema Anterior**: Estratégias híbridas (Skeleton + Fuzzy Line Dict + Zstd) geravam complexidade extrema no *round-trip* (risco de corrupção de dados e dificuldade de manutenção).
- **Solução v8**: `ZstdVectorCompressor` carrega o dicionário `.zdict` uma única vez na inicialização. Compressão O(1), previsível para o *branch predictor* da CPU, com *round-trip* 100% garantido e ratio de ~27% (73% de redução).

## 4. Motores de Busca
- **NexusSearcher (Primário)**: Usa SQLite FTS5 (`tokenize='porter unicode61 remove_diacritics 2'`). Ideal para busca semântica leve e ranqueamento por relevância (`rank`). Retorna snippets dinâmicos limpos.
- **BinarySearcher (Secundário/Avançado)**: Índice estático binário (`vocab.bin` + `postings.bin`). Busca O(log N) com *varint delta encoding*. Extremamente leve, mas requer manutenção de índice paralelo.

## 5. Regras de Ouro (Invariantes de Ma'at)
1. **Nunca** usar parsers de HTML em Python (BeautifulSoup/lxml) no loop principal de extração.
2. **Nunca** indexar artigo por artigo no SQLite sem transações em lote (Pitstop).
3. **Sempre** validar o *round-trip* de descompressão antes de declarar um índice como estável.