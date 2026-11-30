# FASE 0 — Relatório de baseline e diagnóstico inicial
# docs/Research/FASE0_BASELINE_2026-11-30.md

**Projeto:** Thotharchive  
**Data do registro:** 2026-11-30  
**Branch:** `amaranth`  
**Commit de código-base:** `fcd6c50`  
**Blitzplan:** `docs/BLITZPLAN_MANUTENCAO_2026-11.md`  
**Estado:** PARCIAL — evidências iniciais registradas; sondas complementares pendentes.

## 1. Escopo desta coleta

Este documento separa:
1. resultados executados e relatados no Bluebaby pelo mantenedor;
2. observações obtidas por inspeção estática do branch `amaranth`;
3. hipóteses que ainda exigem reprodução.

Nenhum banco de dados foi alterado por esta coleta. Nenhuma correção funcional foi aplicada.

## 2. Ambiente de execução relatado

| Item | Resultado |
|---|---|
| Sistema | Windows 10, versão/build informada 10.0.26300.9974 |
| Python | 3.12.4 |
| Click | 8.4.2 |
| libzim | 3.12.0 |
| psutil | 7.2.2 |
| toml | 0.10.2 |
| zstandard | 0.25.0 |
| pip check | No broken requirements found |
| compileall | SYNTAX_OK |
| imports centrais | CORE_IMPORTS_OK |
| CLI | thotharch 2.0.0 |

O import de módulos centrais emitiu aviso de ausência de `bin/text_processor.dll`. O comando `doxoade metal build` informou sucesso e produziu `text_processor.exe`; uma importação posterior continuou procurando a DLL. Causa ainda não determinada.

## 3. Banco testado

Arquivo: `data/thoth.db`  
Origem: indexação do ZIM `wikipedia_pt_top_mini_2026-10.zim`.

| Métrica | Resultado relatado |
|---|---:|
| Artigos | 50.000 |
| Linhas FTS5 | 50.000 |
| PRAGMA integrity_check | ok |
| Texto bruto | 110,15 MiB |
| BLOB comprimido | 52,65 MiB |
| Arquivo SQLite | 115,63 MiB |
| Razão BLOB/raw | 47,8% |
| Indexação | 114,87 s (aprox.) |
| Throughput final | 439,6 artigos/s |
| Pico RAM | 140,8 MB no relatório final |

A razão de 47,8% refere-se ao tamanho agregado dos BLOBs comprimidos dividido pelo campo `raw_size`; não é a razão total do banco nem do arquivo ZIM. O arquivo SQLite inclui FTS5, índices, páginas e overhead. Portanto, a comparação direta `ZIM → DB` não mede isoladamente a eficácia do codec.

A consulta de `dbstat` não pôde ser executada: o SQLite Python do ambiente respondeu `no such table: dbstat`. Não concluir que a extensão está disponível. Alternativas serão avaliadas na fase de diagnóstico, sem instalar dependências por tentativa.

## 4. CLI — evidências funcionais

Comandos relatados:
- `thotharch search "brasil"`: retornou 10 resultados;
- `thotharch search "computador"`: retornou 10 resultados;
- argumentos posicionais adicionais para caminho do DB foram rejeitados, conforme contrato CLI; a opção correta é `--db`;
- `analyze-dict` recomendou 440 KB para a amostra de 5.000 artigos;
- `discover-patterns --samples 100 <zim>` gerou PatternStore com template, 35 padrões CSS e 146 padrões de linha;
- `train-dict --size 440 <zim>` treinou um dicionário de 440 KB e mediu melhoria de 47,0% sobre a amostra usada no teste.

Os testes de CLI comprovam funcionamento básico para dois termos, mas não cobrem acentos, frases, múltiplos termos, operadores, snippets, ranking, consulta vazia ou resultados inexistentes.

## 5. GUI — evidências funcionais e falha observada

Primeira execução:
- `thotharch gui` anunciou os bancos `thoth_zstd_v8` e `thoth`;
- a ação `get_article_raw` falhou no banco `thoth_zstd_v8` com `no such table: articles`;
- o arquivo `data/thoth_zstd_v8.db` tinha tamanho zero.

Segunda execução:
- o mantenedor removeu o arquivo vazio e executou `thotharch gui --db data/thoth.db`;
- o log informou apenas o banco `thoth`;
- ações de inicialização `js_stage`, `stats`, `suggest`, `search`, `get_article` e `get_article_raw` terminaram sem erro nos registros apresentados.

Classificação:
- **Reproduzido:** descoberta/uso de arquivo DB vazio pode gerar erro de tabela ausente na GUI.
- **Não reproduzido após seleção explícita:** erro de `get_article_raw` na segunda execução.
- **Ainda não validado:** qualidade visual, conteúdo completo, navegação, pesquisa digitada manualmente, estado de erro no frontend e comportamento com múltiplos bancos válidos.
- **Observação:** a exclusão manual do DB vazio foi uma ação anterior do mantenedor, não parte deste diagnóstico. Para próximas sondas, preservar arquivos encontrados e apenas inspecionar.

## 6. Inspeção estática do código

Arquivos centrais inspecionados no branch `amaranth`:
- `thoth_cli.py`
- `src/houses/thoth_engine/searcher.py`
- `src/houses/benzaiten_gui/thoth_window.py`
- `src/houses/benzaiten_gui/handlers.py`
- `src/houses/benzaiten_gui/hermes_router.py`
- `src/houses/benzaiten_gui/ganesha_index.py`
- `utils/nexus_db.py`
- `docs/Architecture/CORE_PIPELINE.md`

### 6.1 Risco P0 — remoção do banco durante indexação

Em `thoth_cli.py`, comando `index`, o código verifica se `Path(db)` existe e executa `Path(db).unlink()` antes de iniciar o pipeline. Não há confirmação, backup ou opção de substituição explícita nesse trecho.

**Consequência:** executar `thotharch index <zim>` com o caminho padrão ou outro caminho já existente pode apagar o banco anterior antes de concluir a nova indexação.

**Ação:** corrigir na Fase 1, após definir política de escrita atômica e reversão. Até lá, não indexar sobre banco existente.

### 6.2 Risco P1 — banco padrão da GUI

O comando `gui` em `thoth_cli.py` usa como padrão `data/thoth_zstd_v8.db`. `ThothWindow` também declara esse nome como banco padrão. A indexação testada foi gravada em `data/thoth.db`.

**Consequência:** a CLI e a GUI podem operar sobre bancos diferentes sem que o usuário perceba, salvo inspeção dos logs ou uso explícito de `--db`.

**Ação:** inventariar política de bancos e compatibilidade antes de escolher um padrão único.

### 6.3 Busca CLI — erros podem parecer ausência de resultados

Em `NexusSearcher.search`, erro `sqlite3.OperationalError` ao executar FTS é capturado, impresso e convertido em lista vazia.

**Consequência:** consumidores podem confundir erro de schema/consulta com uma busca legítima sem resultados.

**Ação:** criar teste que provoque erro de schema em DB temporário e decidir contrato explícito de erro/resultado na Fase 2.

### 6.4 Snippet CLI

O snippet dinâmico procura a consulta completa com `re.escape(query)` no texto descomprimido. A busca FTS transforma tokens em expressões entre aspas. Para consultas com múltiplos termos ou variações de normalização, o resultado pode existir sem que a string integral da consulta apareça no texto.

**Classificação:** hipótese de defeito funcional, requer fixture reproduzível e comparação de resultados/snippets antes de patch.

### 6.5 Descoberta de bancos na GUI

A documentação interna de `ThothWindow` declara busca em múltiplos `data/*.db`. A execução observada tentou usar um arquivo vazio como banco. Ainda falta confirmar o algoritmo de descoberta, validação do schema e isolamento de falhas entre bancos.

### 6.6 Acelerador nativo

O carregador de aceleração procura `text_processor.dll`; a saída observada de `doxoade metal build` foi `text_processor.exe`. Ainda falta localizar a configuração de build e o carregador para determinar se o artefato esperado é DLL, EXE ou se são alvos distintos.

## 7. Matriz inicial de evidências

| ID | Área | Estado | Evidência / próximo passo |
|---|---|---|---|
| F0-001 | Ambiente Python | PASSOU | Python 3.12.4 e pip check OK |
| F0-002 | Sintaxe/imports | PASSOU | compileall e imports centrais OK |
| F0-003 | Integridade DB | PASSOU | 50k artigos/FTS; integrity_check ok |
| F0-004 | CLI search básica | PASSOU PARCIAL | brasil e computador retornaram resultados |
| F0-005 | CLI edge cases | PENDENTE | acentos, frase, múltiplos termos e inexistente |
| F0-006 | GUI boot com DB explícito | PASSOU PARCIAL | ações iniciais registradas sem erro |
| F0-007 | GUI com DB vazio | FALHA REPRODUZIDA | no such table: articles |
| F0-008 | GUI renderização | PENDENTE | validar artigo e frontend por chamadas/logs |
| F0-009 | Indexação não destrutiva | FALHA ESTÁTICA | unlink automático no comando index |
| F0-010 | Distribuição de páginas SQLite | BLOQUEADO | dbstat indisponível no runtime |
| F0-011 | Carregador nativo | PENDENTE | DLL procurada, build reporta EXE |
| F0-012 | Testes automatizados | PENDENTE | inventariar e classificar testes/efeitos colaterais |

## 8. Próxima coleta necessária no Bluebaby

Executar os comandos de inventário e as sondas read-only indicadas na seção 9 do Blitzplan. Em particular:
1. confirmar estado Git e branch;
2. listar todos os bancos e artefatos sem apagar nada;
3. inspecionar schema completo de `data/thoth.db`;
4. verificar contagem FTS, rowids ausentes e integridade;
5. executar consultas de borda pela CLI usando `--db data\thoth.db`;
6. testar a GUI com banco explícito e registrar uma pesquisa e abertura de artigo;
7. inspecionar scripts em `tests/` antes de executá-los, pois há scripts de diagnóstico e limpeza.

## 9. Critério de conclusão da Fase 0

A Fase 0 permanece aberta até:
- inventário local confirmado no Bluebaby;
- schema e integridade FTS caracterizados;
- pesquisa CLI e GUI testadas com casos de referência;
- comportamento de bancos múltiplos e vazios caracterizado;
- testes existentes classificados por risco e utilidade;
- relatório atualizado com evidências de execução e falhas reproduzíveis.

Nenhuma correção funcional deve ser iniciada antes dessa revisão.
