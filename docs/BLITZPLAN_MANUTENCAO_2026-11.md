# BLITZPLAN — Manutenção do Thotharchive
# docs/BLITZPLAN_MANUTENCAO_2026-11.md

**Projeto:** Thotharchive / Doxarchives  
**Branch de trabalho:** `feature/update-manager-core`  
**Baseline documental/UP:** `53ea17f` — contrato UP-0/UP-1 consolidado, 2026-12-14  
**Ambiente de referência:** Bluebaby, Windows 10 build 26300, Python 3.12.4  
**Protocolo:** ProDeNov (documento de referência fornecido pelo mantenedor)  
**Estado:** UP-0 concluído; UP-1 definido; UP-2, UP-3 e UP-4 concluídas e validadas no Windows/Python 3.12.4; UP-5 implementada e validada localmente no Windows/Python 3.12.4; UP-6A implementada e validada localmente no Windows/Python 3.12.4; UP-6B implementada e validada localmente no Windows/Python 3.12.4; UP-6C implementada e validada localmente no Windows/Python 3.12.4; UP-6D implementada e validada localmente no Windows/Python 3.12.4; UP-6E implementada e validada localmente no Windows/Python 3.12.4; UP-6F (endurecimento após revisão) implementada na branch de trabalho, aguardando validação local.

---

## 1. Requisição e objetivo

Retomar a manutenção do Thotharchive após período sem procedimento consistente de desenvolvimento. O objetivo imediato é recuperar previsibilidade e capacidade de revisitação: entender o que existe, reproduzir os defeitos, registrar evidências e só então corrigir.

Escopo inicial:
- busca CLI e FTS5;
- busca, sugestões, abertura e renderização de artigos na GUI Benzaiten;
- seleção e roteamento de bancos SQLite;
- compressão/descompressão e integridade do conteúdo;
- telemetria, logging, diagnósticos e testes;
- segurança do fluxo de indexação e preservação de bancos.

Fora do escopo inicial: reescrever a arquitetura, substituir SQLite/FTS5 ou Zstandard, alterar o formato do banco, otimizar desempenho sem medição, ou remover módulos antigos antes de determinar seu papel.

## 2. Contexto técnico conhecido

### 2.1 Ambiente e execução já observados

No Bluebaby:
- Python 3.12.4;
- dependências instaladas: Click 8.4.2, libzim 3.12.0, psutil 7.2.2, toml 0.10.2, zstandard 0.25.0;
- `pip check` sem dependências quebradas;
- `compileall` em `src utils thoth_cli.py` passou;
- imports centrais passaram;
- `thotharch --version` retornou 2.0.0;
- `doxoade metal build` concluiu, mas o import seguinte ainda informou ausência de `bin/text_processor.dll` (a saída do build foi `text_processor.exe`). Investigar sem presumir que o build falhou ou que a DLL é necessária ao fluxo atual;
- indexação de `wikipedia_pt_top_mini_2026-10.zim` terminou em aproximadamente 114,9 s, com 50.000 artigos;
- `data/thoth.db`: 50.000 artigos, 50.000 linhas FTS, `PRAGMA integrity_check = ok`, 110,15 MB de texto bruto, 52,65 MB de BLOB comprimido, 115,63 MB de arquivo SQLite;
- a CLI retornou resultados plausíveis para `brasil` e `computador`;
- a GUI inicialmente abriu também um banco vazio `thoth_zstd_v8.db`, causando aviso `no such table: articles` na ação `get_article_raw`;
- após remover o banco vazio e executar explicitamente `thotharch gui --db data/thoth.db`, as ações de inicialização, busca, artigo e artigo bruto foram concluídas sem erro nos logs apresentados.

Os resultados acima são evidências do ambiente e execução relatados pelo mantenedor, não substituem uma suíte de testes repetível.

### 2.2 Arquitetura identificada por inspeção do branch

- CLI: `thoth_cli.py` (Click).
- Pipeline: `src/houses/thoth_engine/` (extração ZIM, processamento, codec, STRAP e persistência Hades).
- GUI: `src/houses/benzaiten_gui/` (ThothWindow, handlers, HermesRouter, frontend, Ganesha).
- Busca CLI: `src/houses/thoth_engine/searcher.py` (`NexusSearcher`, SQLite FTS5 e descompressão sob demanda).
- Banco auxiliar: `utils/nexus_db.py`.
- Testes e sondas: `tests/`, além de scripts de diagnóstico na raiz.
- Arquitetura documentada: `docs/Architecture/CORE_PIPELINE.md`.

### 2.3 Riscos concretos já identificados — ainda não corrigir nesta fase

1. **Proteção contra sobrescrita na indexação:** a inspeção de `thoth_cli.py` confirmou que o comando `index` verifica se o caminho do banco já existe e interrompe a operação com `click.ClickException`. Não executa `Path(db).unlink()` nem apaga o banco existente. A política atual preserva o arquivo; manter teste de regressão para impedir sobrescrita acidental.
2. **Banco padrão da GUI divergente:** `thoth_cli.py` define o padrão do comando GUI como `data/thoth_zstd_v8.db`; `ThothWindow` também define esse caminho como `_DEFAULT_DB`. O banco recém-indexado e usado na CLI é `data/thoth.db`. A divergência explica a necessidade de passar `--db` explicitamente e pode criar confusão de acervo.
3. **Descoberta de múltiplos bancos:** a documentação de `ThothWindow` declara busca em todos os bancos `data/*.db`. A descoberta precisa distinguir banco válido de arquivo SQLite vazio/incompleto e reportar claramente cada banco ignorado.
4. **Tratamento de erros de busca:** `NexusSearcher.search` captura `sqlite3.OperationalError`, imprime mensagem e retorna lista vazia. Isso pode tornar erro estrutural indistinguível de ausência legítima de resultados para consumidores superiores.
5. **Snippet CLI:** `NexusSearcher._create_dynamic_snippet` procura a string inteira da consulta no texto descomprimido. Consultas com múltiplos termos, acentos, normalização ou tokenização podem localizar resultados FTS mas não centralizar o snippet no termo esperado. Verificar com casos reproduzíveis antes de alterar.
6. **Métrica de compressão:** o tamanho total do DB inclui FTS, índices, páginas e overhead; não deve ser comparado diretamente ao tamanho do ZIM como se fosse somente conteúdo comprimido. Medir separadamente conteúdo bruto, BLOB comprimido, FTS e overhead.
7. **Acelerador nativo:** o aviso procura `text_processor.dll`, enquanto o comando de build reportou `text_processor.exe`. Rastrear configuração, artefatos e carregador; não reconstruir nem mover binários por tentativa.

## 3. Complexidade ProDeNov

| Dimensão | Avaliação inicial | Motivo |
|---|---|---|
| Third-party | Média | Python 3.12, Zstandard, SQLite/FTS5, WebView2/Benzaiten e acelerador C; `libzim`/Kiwix opcionais |
| Devflow | Alta | Vários módulos, scripts exploratórios e testes históricos; ausência de procedimento uniforme |
| Rabbit hole | Média/alta | Múltiplos bancos, codecs, dicionários e caminhos de GUI/CLI |
| Sensibilidade | Alta | Pipeline de indexação e escrita SQLite; GUI assíncrona/multibanco |
| Revisitação | Alta | Necessário recuperar mapa de arquitetura, evidências e testes confiáveis |
| Particularidades | Alta | Banco padrão divergente, arquivo vazio descoberto e artefato nativo com nome/extensão divergente |

A avaliação é provisória e será revista com os dados da Fase 0.

## 4. Esboço do sistema e boundaries

Fluxo principal esperado, a validar no código e em execução:

`ZIM → Extractor → STRAP/Processor → Pattern/Compression Codec → Hades SQLite → FTS5/NexusSearcher → Hermes handlers → Benzaiten/WebView2`

Responsabilidades:
- **Extractor:** leitura do ZIM e emissão de artigos/metadados.
- **STRAP:** coordenação streaming, lotes, backpressure e pitstops.
- **Codec:** transformação/compressão e round-trip do conteúdo.
- **Hades/DB:** persistência, schema, transações, FTS5 e integridade.
- **NexusSearcher:** consulta FTS, ranking e snippets CLI.
- **ThothWindow/Handlers:** roteamento de bancos e ações da GUI.
- **Hermes:** protocolo request/response e logging das ações.
- **Frontend/Benzaiten:** interação e apresentação; não deve esconder erros de backend.

A Fase 0 deve mapear as dependências reais, inclusive as delegações a Doxoade e componentes nativos, antes de assumir que este esboço é completo.

## 5. Fases e roteiro de implementação/testagem (RIT)

### Fase 0 — Inventário, baseline e diagnóstico (AGORA)

**Objetivo:** estabelecer estado reproduzível e mapa do sistema sem alterar comportamento.

Tasklist:
- [ ] Registrar branch, commit, working tree, Python, pip e dependências.
- [ ] Registrar árvore de diretórios e módulos centrais.
- [ ] Identificar todos os arquivos de banco e seus tamanhos; nunca abrir um banco de produção para escrita durante o inventário.
- [ ] Levantar schema, tabelas, índices, FTS, contagens, integridade, freelist e PRAGMAs.
- [ ] Validar relações entre `articles` e `articles_fts`, inclusive órfãos e divergências de rowid.
- [ ] Executar consultas de referência em CLI: termo comum, termo específico, acentuado, frase, múltiplos termos, termo inexistente e caracteres especiais.
- [ ] Reproduzir a GUI com caminho explícito do banco; registrar ações Hermes, duração, status, erros e payload resumido.
- [ ] Verificar busca, sugestões, abertura de artigo e abertura de conteúdo bruto de ponta a ponta.
- [ ] Catalogar os testes existentes e executá-los sem executar scripts que escrevam ou removam dados sem revisão prévia.
- [ ] Produzir relatório da Fase 0 em `docs/Research/` ou atualizar este Blitzplan com evidências e referências.
- [ ] Estabelecer baseline de regressão que rode em banco temporário/fixture, sem depender do ZIM completo.

**Checklist de saída:**
- [ ] Nenhum arquivo de dados original alterado.
- [ ] Sintomas reproduzidos ou classificados como não reproduzidos.
- [ ] Cada falha tem localização, ação, contexto, log/traceback, origem provável e consequência.
- [ ] Mapa de módulos/dependências e matriz de testes preenchidos.
- [ ] Fase 1 pode começar sem hipóteses críticas não verificadas.

**Plano A:** executar sondas read-only diretamente no Bluebaby e armazenar saída em relatório versionável.  
**Plano B:** se uma sonda puder bloquear ou modificar dados, trabalhar sobre cópia verificada do banco; se o ambiente GUI não permitir automação, instrumentar Hermes/handlers e usar chamadas de teste diretas sem depender de screenshot.

### Fase 1 — Segurança de dados e contrato do banco

Prioridade P0. Corrigir o risco de exclusão automática do DB no comando `index`; definir política explícita de criação/substituição, backup e dry-run. Formalizar schema e contrato de descoberta de bancos. Nenhuma migração sem cópia e teste de reversão.

Plano A: escrita atômica em DB temporário + validação + troca controlada.  
Plano B: manter banco anterior intacto e gravar em novo caminho versionado.

### Fase 2 — Busca e consistência FTS5

Prioridade P0. Separar erro de consulta de resultado vazio; testar normalização, acentos, operadores, múltiplos termos, ranking, limites e snippets; validar consistência FTS e política de rebuild.

Plano A: corrigir o menor componente que falhar nos testes.  
Plano B: fallback explícito e observável para consulta simples, sem mascarar erro estrutural.

### Fase 3 — GUI, Hermes e observabilidade

Prioridade P0/P1. Normalizar seleção de banco; validar descoberta multibanco; criar logging estruturado com request id, ação, banco, duração, status e exceção; testar ações de UI pelo protocolo Hermes sem depender de screenshot.

Plano A: testes de integração do router/handlers com janela simulada ou backend isolado.  
Plano B: sondas diretas dos handlers + logs estruturados; screenshot fica apenas como evidência visual complementar.

### Fase 4 — Integridade, codec e compressão

Prioridade P1. Verificar round-trip em amostras, dicionário correto por banco, compatibilidade entre versões, perda/truncamento e métricas separadas por camada.

Plano A: corpus de fixtures com conteúdo conhecido e hashes.  
Plano B: auditoria de amostra extraída do ZIM original e comparação por artigo.

### Fase 5 — STRAP, performance e recursos

Prioridade P2. Medir throughput por estágio, RAM de pico, CPU, tamanho de batch, pitstops, backpressure e custo de I/O. Otimizar somente gargalos medidos.

Plano A: benchmark reproduzível em ZIM mini.  
Plano B: microbenchmarks isolados dos workers e do banco.

### Fase 6 — Consolidação e revisitação

Prioridade P1. Consolidar testes automatizados, Typhon/diagnóstico, documentação operacional, changelog e roteiro de manutenção. Remover legado somente com evidência de não uso e substituição validada.

Plano A: testes pytest/unittest e smoke tests CLI/GUI.  
Plano B: autotestes locais por módulo conforme ProDeNov 3.1.9, preservando execução simples.

## 6. Tasklist de testes e regressão

| ID | Teste | Critério |
|---|---|---|
| T-001 | Import/compileall | Sem SyntaxError/import crítico |
| T-002 | CLI help/version | Comandos e versão coerentes |
| T-003 | DB integrity | `integrity_check=ok` |
| T-004 | FTS count/consistency | Contagem e rowids coerentes |
| T-005 | CLI search | Resultados relevantes e snippets úteis |
| T-006 | Query edge cases | Sem crash; vazio distinto de erro |
| T-007 | GUI boot | Banco explícito correto; sem DB fantasma |
| T-008 | Hermes actions | search/suggest/get_article/get_article_raw com status registrado |
| T-009 | Article rendering | HTML/texto sem erro e sem conteúdo vazio inesperado |
| T-010 | Codec round-trip | Conteúdo descomprimido bate com fixture/hash |
| T-011 | Index safety | DB existente nunca é apagado silenciosamente |
| T-012 | Regression | Todos os testes anteriores passam após cada patch |

## 7. Diagnóstico e observabilidade exigidos

Cada evento operacional relevante deve, quando aplicável, responder:
- onde ocorreu (módulo, função, arquivo);
- o que ocorreu (ação/operação);
- quem iniciou (CLI, GUI, worker, request id);
- quando (timestamp com fuso);
- quanto (duração, bytes, linhas/artigos, RAM);
- por quê (exceção, código de erro, condição);
- origem e consequência (banco, etapa anterior, impacto no dado).

Não converter exceção em lista vazia ou sucesso aparente sem registrar status de falha. Logs devem ser úteis sem despejar conteúdo privado dos artigos. A telemetria deve identificar o banco e a versão do pipeline.

## 8. Segurança, reversibilidade e regras de execução

- Branch de trabalho desta frente: `feature/update-manager-core`; não alterar `master`, `main`, `amaranth` ou a branch de backup.
- Não usar force push.
- Não apagar, renomear, migrar ou sobrescrever banco original durante diagnóstico.
- Fazer cópia consistente antes de testes de escrita; registrar tamanho e SHA-256.
- Preferir DB temporário para testes de indexação e GUI.
- Não rodar `thotharch index` apontando para banco existente até corrigir ou contornar o comportamento destrutivo.
- Não usar `doxoade metal build` como sonda repetida sem identificar saída esperada e caminho de carga da DLL.
- Cada alteração: discussão → patch mínimo → teste focado → regressão → revisão de diff.
- Se o diagnóstico contradizer o plano, parar e revisar a fase; não improvisar correção.

## 9. Fase 0 — comandos iniciais (Windows CMD)

Executar na raiz do clone Bluebaby com a venv ativa. Estes comandos são de leitura, exceto a criação do arquivo de relatório se redirecionados; não executar indexação.

```bat
echo ==== REPOSITORIO ====
git status --short --branch
git log -1 --oneline
git remote -v
python --version
python -m pip check

echo ==== ARQUIVOS DE DADOS ====
dir data
dir data\*.db
dir data\*.zdict
dir data\*.ptst

echo ==== TESTES EXISTENTES ====
dir tests /s /b
```

Sonda SQLite read-only (não chama `CREATE`, `UPDATE`, `DELETE`, `VACUUM` ou `REINDEX`):

```bat
python -c "import sqlite3, pathlib; p=pathlib.Path(r'data/thoth.db').resolve(); u=p.as_uri()+'?mode=ro'; c=sqlite3.connect(u,uri=True); print('DB',p,'BYTES',p.stat().st_size); print('INTEGRITY',c.execute('PRAGMA integrity_check').fetchone()[0]); print('TABLES',c.execute(\"SELECT name,sql FROM sqlite_master WHERE type IN ('table','index') ORDER BY type,name\").fetchall()); print('COUNTS',c.execute('SELECT (SELECT COUNT(*) FROM articles),(SELECT COUNT(*) FROM articles_fts)').fetchone()); print('PAGE',c.execute('PRAGMA page_size').fetchone()[0],c.execute('PRAGMA page_count').fetchone()[0],c.execute('PRAGMA freelist_count').fetchone()[0]); c.close()"
```

Consultas de referência, uma por vez:

```bat
thotharch search "brasil" --db data\thoth.db --limit 10
thotharch search "computador" --db data\thoth.db --limit 10
thotharch search "não" --db data\thoth.db --limit 10
thotharch search "termo_inexistente_ProDeNov" --db data\thoth.db --limit 10
```

GUI com banco explícito:

```bat
thotharch gui --db data\thoth.db
```

Durante a GUI, executar pesquisas e abrir ao menos um artigo; guardar o log completo do terminal. Não apagar bancos vazios nesta fase: apenas registrar sua existência, tamanho, schema e origem.

## 10. Critério para iniciar a Fase 1

A Fase 1 só começa depois da revisão conjunta do relatório da Fase 0. A autorização geral para manutenção não elimina a exigência de evidência, revisão de diff e preservação dos dados. Nenhum patch funcional está incluído neste commit de planejamento.

---

## 11. Frente arquitetural — Gerenciamento centralizado de recursos de compressão

**Status:** Planejamento aprovado; implementação ainda não iniciada nesta frente.  
**Prioridade:** P1 — integridade, codec e compressão (extensão da Fase 4).  
**Branch de trabalho:** `amaranth`.

### 11.1. Objetivo

Criar uma camada central para descobrir, resolver, validar, carregar, reutilizar, invalidar e liberar os recursos utilizados na compressão e descompressão de cada banco.

O princípio arquitetural é: **o banco define o perfil; o gerenciador administra os recursos; o contexto isola os recursos carregados; os consumidores apenas utilizam os serviços disponibilizados.**

A centralização segue a motivação observada no DNM do Doxoade: evitar que vários módulos implementem separadamente políticas de descoberta e gerenciamento de dependências. O gerenciador não deverá implementar os algoritmos de compressão.

### 11.2. Problema que motiva a frente

A inspeção e os testes realizados identificaram responsabilidades distribuídas:

- `HadesIndexerV8` carregava seu PatternStore diretamente.
- `NexusSearcher` possuía lógica própria para localizar dicionários Zstandard.
- `pattern_codec.py` utilizava um singleton global como caminho normal para obter o PatternStore.
- Os handlers da GUI não associavam explicitamente um PatternStore próprio a cada banco.
- A seleção automática do primeiro arquivo `.zdict` encontrado não garantia correspondência com o banco.
- A resolução baseada no diretório de execução tornava o resultado dependente do modo como o programa era iniciado.

Esse desenho não oferece isolamento suficiente para abrir e consultar bancos com perfis de compressão distintos simultaneamente.

### 11.3. Princípios e invariantes

1. **Isolamento por banco:** cada banco terá um contexto próprio. Um contexto não poderá utilizar acidentalmente o PatternStore de outro banco.
2. **Responsabilidade centralizada:** indexador, pesquisa, pipeline e GUI não procurarão nem escolherão recursos por conta própria.
3. **Associação explícita:** dicionário, compressor, descompressor e PatternStore serão disponibilizados pelo contexto correspondente.
4. **Resolução determinística:** caminhos não dependerão do diretório de execução do processo.
5. **Integridade verificável:** recursos serão validados por existência, formato esperado e SHA-256.
6. **Falhas explícitas:** ausência, incompatibilidade ou divergência de hash deverá produzir diagnóstico identificável; não haverá fallback silencioso para outro recurso.
7. **Compatibilidade controlada:** bancos legados terão adaptador explícito. Ausência de metadados não autoriza escolher arbitrariamente o primeiro `.zdict`.
8. **Ciclo de vida definido:** carregamento, cache, invalidação e liberação serão responsabilidades do gerenciador/contexto.
9. **Preservação:** nenhuma migração ou reindexação de banco real fará parte dos testes desta frente.

### 11.4. Módulos previstos

Diretório: `src/houses/thoth_engine/`.

| Módulo | Responsabilidade |
|---|---|
| `compression_manager.py` | Descoberta, resolução, validação, carregamento, cache, invalidação e liberação dos recursos. |
| `compression_context.py` | Contexto isolado de recursos carregados para um banco. |
| `compression_metadata.py` | Leitura, gravação e validação do perfil persistido. |
| `pattern_codec.py` | Codificação e decodificação utilizando recursos explicitamente recebidos. |
| `pattern_store.py` | Persistência e aplicação dos padrões HTML. |
| `zstd_vector_compressor.py` | Implementação existente do compressor com dicionário; integração via contexto, sem duplicar sua responsabilidade. |

Os nomes e as interfaces finais deverão respeitar os módulos existentes e ser confirmados antes de criar arquivos redundantes.

### 11.5. Perfil de compressão por banco

Proposta inicial de tabela:

```sql
CREATE TABLE compression_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    schema_version INTEGER NOT NULL,
    codec_name TEXT NOT NULL,
    dict_relpath TEXT,
    dict_sha256 TEXT,
    pattern_relpath TEXT,
    pattern_sha256 TEXT
);
```

O registro único representa o perfil ativo do banco na primeira versão. O esquema definitivo deverá ser compatibilizado com o schema atual e sua estratégia de versionamento antes de qualquer migração.

**Caminhos:** os recursos serão registrados por caminhos relativos ao diretório-base do banco, com separadores `/`. Exemplo:

```text
data/
├── thoth.db
├── dicts/
│   └── thoth_dictionary.zdict
└── thoth_patterns.ptst
```

Perfil correspondente:

```text
dict_relpath    = dicts/thoth_dictionary.zdict
pattern_relpath = thoth_patterns.ptst
```

Os caminhos absolutos serão derivados somente em runtime. A primeira versão restringirá os recursos à pasta-base permitida do banco. Caminhos absolutos não autorizados, tentativa de escape por `..` e escapes por links simbólicos deverão ser rejeitados. Suporte a raízes externas poderá ser projetado posteriormente por configuração explícita.

**Integridade:** o SHA-256 de cada recurso será calculado e comparado ao valor registrado antes do uso. Divergência deverá bloquear o carregamento daquele perfil, sem substituição automática.

**Observação de escopo:** a tabela representa uma extensão versionada do schema, apesar de alterações no formato do banco estarem fora do escopo geral inicial deste Blitzplan. Portanto, a extensão só será implementada após inspeção do schema real, definição da versão, teste em banco temporário e plano de reversão. Não haverá alteração automática de bancos existentes.

### 11.6. Interfaces conceituais

Gerenciador:

```python
class CompressionResourceManager:
    def resolve_database(self, db_path):
        ...

    def load_context(self, db_path):
        ...

    def create_profile(self, db_path, dict_path=None, pattern_path=None):
        ...

    def validate_profile(self, db_path):
        ...

    def release(self, db_path=None):
        ...
```

Contexto:

```python
class CompressionContext:
    def compress_text(self, text):
        ...

    def compress_html(self, html):
        ...

    def decompress_blob(self, blob):
        ...

    def get_metadata(self):
        ...

    def close(self):
        ...
```

As assinaturas são contratos conceituais, não código autorizado para implementação literal. Antes do patch, deverão ser examinadas as interfaces concretas do compressor, PatternStore, indexador e pesquisador. O cache deverá considerar identidade do banco e identidade/integridade do perfil, sem reutilizar contexto incompatível.

### 11.7. Integração prevista

**HadesIndexerV8:** receberá um contexto e usará o PatternStore associado ao banco para comprimir HTML. O texto limpo continuará alimentando o índice textual/FTS.

**StrapPipeline:** obterá o contexto correspondente antes de iniciar a indexação e o encaminhará ao indexador.

**NexusSearcher:** receberá o contexto do banco consultado e utilizará seus recursos para descompressão. Não fará descoberta independente de dicionários.

**Benzaiten GUI / handlers:** cada banco aberto terá seu próprio contexto e seus próprios handlers associados. Fechar o banco deverá liberar o contexto correspondente, respeitando referências ainda em uso.

Fluxo esperado:

```text
CLI / GUI / Pipeline
        |
        v
CompressionResourceManager
        |
        v
CompressionContext (por banco)
        |
        +---- Dicionário Zstandard
        +---- Compressor / Descompressor
        +---- PatternStore
        |
        v
Codec e consumidores
```

### 11.8. Compatibilidade com bancos e blobs existentes

Serão distinguidas três situações:

- **Perfil válido:** carregar exclusivamente os recursos declarados e validados.
- **Perfil ausente:** reconhecer banco legado e utilizar adaptador explícito, após identificar seus recursos com evidência. Não escolher arquivos por ordem de diretório.
- **Perfil inválido:** interromper a operação com diagnóstico específico; não substituir recursos silenciosamente.

A leitura deverá preservar compatibilidade com:

- blobs Zstandard puros;
- blobs com flag legado;
- blobs com flag de PatternStore.

A migração de bancos legados será operação separada, explícita, testada em cópia e reversível. Não será misturada ao carregamento normal.

### 11.9. Fases de implementação — RIT específico

**CR-0 — Preservação e baseline**

- [ ] Confirmar branch, commit e estado do working tree.
- [ ] Revisar o schema atual e os módulos de compressão no commit de trabalho.
- [ ] Confirmar os testes focados existentes.
- [ ] Garantir que todos os novos testes usem bancos e recursos temporários.
- [ ] Registrar os formatos de blob e os caminhos legados observados.
- [ ] Não alterar dados operacionais.

**CR-1 — Metadados**

- [ ] Definir versão e contrato do perfil.
- [ ] Implementar leitura/gravação em banco temporário.
- [ ] Validar campos, caminhos, formato e hashes.
- [ ] Testar perfil válido, ausente, incompleto, incompatível e com hash divergente.
- [ ] Definir estratégia de reversão antes de qualquer migração real.

**CR-2 — CompressionContext**

- [ ] Implementar contexto isolado por banco.
- [ ] Associar dicionário, compressor, descompressor e PatternStore.
- [ ] Definir fechamento e liberação.
- [ ] Testar contextos sem recursos opcionais, com PatternStore e com dicionário.

**CR-3 — CompressionResourceManager**

- [ ] Implementar resolução determinística.
- [ ] Implementar carregamento a partir do perfil.
- [ ] Implementar cache com chave de identidade/integridade.
- [ ] Implementar invalidação e liberação.
- [ ] Rejeitar caminhos inseguros e recursos alterados.
- [ ] Provar que não há seleção arbitrária de arquivos.

**CR-4 — Indexador e pipeline**

- [ ] Adaptar `HadesIndexerV8` para receber contexto.
- [ ] Remover descoberta/carregamento duplicado do indexador.
- [ ] Adaptar `StrapPipeline` para obter e encaminhar o contexto.
- [ ] Verificar compressão de HTML e preservação do texto FTS.

**CR-5 — Pesquisa e GUI**

- [ ] Adaptar `NexusSearcher` para receber contexto.
- [ ] Adaptar `make_handlers` e `ThothWindow`.
- [ ] Associar um contexto a cada banco aberto.
- [ ] Testar abertura, uso intercalado e fechamento de múltiplos bancos.

**CR-6 — Compatibilidade e consolidação**

- [ ] Testar blobs puros, legados e PatternStore.
- [ ] Testar leitura de bancos sem perfil por adaptador explícito.
- [ ] Eliminar singleton global do fluxo normal.
- [ ] Revisar exceções e diagnósticos.
- [ ] Executar regressão focada e revisar diff.
- [ ] Documentar limitações restantes e procedimento de migração, se necessário.

### 11.10. Teste fundamental de isolamento

Criar dois bancos temporários com PatternStores distintos:

```text
temp/
├── banco_a/
│   ├── banco_a.db
│   └── thoth_patterns.ptst
└── banco_b/
    ├── banco_b.db
    └── thoth_patterns.ptst
```

Procedimento:

1. Carregar o contexto A e o contexto B.
2. Codificar HTML com A e com B.
3. Alternar operações entre os dois contextos.
4. Descomprimir cada blob com o contexto correspondente.
5. Confirmar igualdade byte a byte do conteúdo recuperado.
6. Verificar que a operação em A não modifica o estado de B.
7. Tentar usar o contexto incorreto e verificar rejeição quando a incompatibilidade puder ser detectada pelo perfil, hash ou formato.
8. Repetir o princípio com dicionários Zstandard diferentes.

O teste não deverá depender de arquivos de `data/` nem de bancos reais.

### 11.11. Matriz mínima de regressão

| ID | Caso | Critério |
|---|---|---|
| CR-T01 | Perfil válido | Recursos corretos carregados. |
| CR-T02 | Perfil ausente | Caminho legado explícito; sem seleção arbitrária. |
| CR-T03 | Hash divergente | Carregamento bloqueado e erro identificável. |
| CR-T04 | Caminho inseguro | Rejeição sem acesso fora da raiz permitida. |
| CR-T05 | Dois PatternStores | Round-trip independente por banco. |
| CR-T06 | Dois dicionários | Compressão/descompressão com o dicionário correspondente. |
| CR-T07 | Operações intercaladas | Nenhuma contaminação entre contextos. |
| CR-T08 | Cache | Reutilização apenas quando identidade e perfil coincidirem. |
| CR-T09 | Invalidação | Recurso alterado não permanece válido no cache. |
| CR-T10 | Liberação | Contexto fechado não continua disponível para uso. |
| CR-T11 | Blob puro/legado | Leitura preservada conforme contrato. |
| CR-T12 | GUI multibanco | Cada banco usa seu contexto e seus handlers. |

### 11.12. Critérios de aceitação

A frente será considerada concluída quando:

1. Cada banco tiver um perfil identificável ou um caminho legado explícito.
2. Cada contexto carregar somente os recursos correspondentes ao banco.
3. A resolução não depender do diretório de execução.
4. Recursos forem validados antes do uso.
5. O cache não compartilhar recursos incompatíveis.
6. Indexador e pesquisador utilizarem o contexto recebido.
7. A GUI mantiver bancos simultâneos com perfis distintos.
8. Os formatos legados previstos continuarem legíveis.
9. A suíte focada passar em ambiente temporário.
10. Nenhum dado real tiver sido modificado durante os testes.

### 11.13. Fora do escopo desta frente

- Compressão distribuída entre máquinas.
- Repositório externo compartilhado de recursos.
- Histórico de múltiplos perfis por artigo.
- Migração automática em massa de bancos existentes.
- Treinamento automático de dicionários.
- Alteração do algoritmo de descoberta de padrões.
- Substituição do Zstandard.

Esses itens poderão ser avaliados após estabilização do gerenciador.

### 11.14. Regra de execução

Cada alteração seguirá: **inspeção → hipótese registrada → patch mínimo → teste focado → regressão → revisão de diff**.

A implementação começará pelo teste de isolamento e pelo núcleo de metadados/contexto/gerenciador. A integração com indexador, pesquisador e GUI ocorrerá somente depois que o núcleo demonstrar isolamento em bancos temporários.

Nenhum patch funcional ou migração de banco está autorizado por esta seção de planejamento. A autorização de implementação deverá ocorrer por etapa, após revisão das evidências e do diff.

---

## 12. Frente UP — Pacotes de atualização

**Status:** UP-0 a UP-4 concluídos e validados; UP-5 implementada e aguardando validação local.  
**Objetivo:** construir um fluxo simples para gerar, validar, aplicar e reverter pacotes de atualização do código do Thotharchive/DoxArchives.

### 12.1. Estratégia e limites

A implementação seguirá uma abordagem **Quick and Dirty controlada**: reduzir cerimônias e atrito no ciclo de desenvolvimento, sem abrir mão de contratos mínimos, integridade do pacote, diagnóstico e possibilidade de recuperação.

O banco de dados será **reprocessado**, portanto esta frente não implementará migração de bancos existentes. A atualização do código e o reprocessamento do banco serão operações distintas.

Regras de escopo iniciais:

- O pacote inicial será voltado ao código e aos recursos estritamente necessários para executar a versão.
- Bancos SQLite, ZIM e demais dados operacionais não serão incluídos nem sobrescritos pelo aplicador.
- Dicionários e PatternStores permanecerão externos ao pacote inicial, salvo decisão explícita posterior.
- Configurações só serão incluídas quando forem controladas pelo projeto e houver política clara para preservar configurações locais.
- Dependências deverão ser declaradas e verificadas; o pacote não presumirá que o ambiente possui tudo instalado.
- O reprocessamento produzirá um novo banco. O banco anterior deverá permanecer preservado até a validação do novo resultado.
- Não haverá migração automática ou conversão de bancos antigos nesta frente.

### 12.2. Contrato do pacote — UP-1

**Decisão:** ZIP é o formato oficial do pacote de atualização v1. O pacote é conservador: instala e substitui somente arquivos autorizados; não remove automaticamente arquivos antigos que estejam ausentes no pacote.

Estrutura:

```text
thotharchive-update.zip
├── manifest.json
└── payload/
    ├── thoth_cli.py
    ├── pyproject.toml
    ├── requirements.txt
    ├── metalcraft.toml
    ├── src/
    ├── utils/
    └── thirdparty/
```

O manifesto conceitual terá o formato `thotharchive.update/v1` e identificará projeto, versão do projeto, commit de origem, requisitos de runtime, dependências e arquivos. Cada arquivo listado deverá registrar caminho relativo, tamanho em bytes, SHA-256 e papel. O gerador preencherá os valores reais; exemplos de manifesto não constituem valores finais.

**Inventário UP-0 — inclusão inicial:**

- Incluir código necessário de `src/`, `utils/` e `thirdparty/`, além de `thoth_cli.py`, `pyproject.toml`, `requirements.txt` e `metalcraft.toml`.
- Incluir a árvore `src/houses/benzaiten_gui/frontend/` preservando a estrutura: HTML, parciais, CSS e JavaScript efetivamente carregados. Excluir `_preview.html`, que é artefato de pré-visualização.
- Incluir fontes C e headers necessários do acelerador nativo. Não distribuir `text_processor.exe` como se fosse a biblioteca carregável esperada pelo runtime; binários nativos só poderão entrar em pacotes específicos de plataforma após validação.
- `main.py` permanece fora do pacote inicial: é uma entrada alternativa, não declarada pelo pacote e dependente de caminhos locais de ZIM/DB.
- `data/` inteira é protegida pelo aplicador, mesmo que contenha arquivos versionados no repositório.

**Exclusões do pacote inicial:** bancos SQLite, ZIM, telemetria, logs, dicionários, PatternStores, forensic fixtures, skeletons HTML, `tests/`, `experiments/`, `autopilot.py`, arquivos `.pyc`, caches, ambientes virtuais e dados operacionais. Dicionários e PatternStores permanecem recursos externos.

**Dependências e integrações:**

- `pyproject.toml` será a fonte única da versão do projeto; a CLI deverá obter sua versão dos metadados do pacote, eliminando a divergência observada entre `1.0.0` e `2.0.0`.
- Dependências Python do runtime deverão ser declaradas e verificadas antes da aplicação. Na v1, o aplicador não instalará dependências automaticamente; instalação será uma ação explícita e separada.
- `libzim` será opcional, destinado a diagnóstico/testes e não exigido pelo runtime principal. A inspeção encontrou imports somente em `tests/test_libzim_diag.py` e `tests/test_zim_reader.py`, sem import no código de produção Python. O leitor ZIM próprio permanece o caminho principal.
- `kiwix-tools` não substitui isoladamente `libzim`: sua cadeia inclui `libkiwix` e `libzim`. `zimdump` pertence ao projeto `openzim/zim-tools`; a integração deve continuar opcional e dependente de ferramenta externa por plataforma.
- O código legado atual em `thirdparty/installer.py` baixa um ZIP de `kiwix-tools`, extrai-o com `extractall()` e procura `zimdump.exe`. Além disso, `extractor_kiwix.py` aciona esse instalador automaticamente quando o executável não existe. Esse comportamento existente não é executado pelo gerenciador de atualizações; a revisão do instalador e a retirada/alteração do auto-install ficam fora do UP-4 e exigem etapa própria.
- WebView2 e componentes nativos Doxoade/Benzaiten são requisitos externos declarados; não serão empacotados como dependências Python.

**Validação obrigatória do pacote:** rejeitar manifesto inválido/incompleto, caminhos absolutos, traversal (`..`), caminhos Windows inválidos, entradas duplicadas, symlinks, arquivos ausentes, tamanho divergente, hash divergente, destinos não autorizados/protegidos, incompatibilidade de Python e dependências requeridas ausentes. Rejeitar ZIP criptografado, estruturalmente inválido ou com expansão/tamanho acima dos limites definidos pelo validador, para mitigar ZIP bombs.

**Integridade e autenticidade:** SHA-256 comprova que o conteúdo corresponde ao manifesto, mas não autentica o emissor. Assinatura digital fica fora da v1 e poderá ser adicionada em versão futura.

**Política de destinos e conflitos:**

- Allowlist inicial: `src/`, `utils/`, `thirdparty/`, `thoth_cli.py`, `pyproject.toml`, `requirements.txt`, `metalcraft.toml` e os assets GUI explicitamente inventariados.
- Proteger sempre: `data/`, `.git/`, `.venv/`, `venv/`, `.doxoade/`, `.thoth-update/` e qualquer DB, ZIM, dicionário, PatternStore, log ou telemetria.
- Não apagar automaticamente arquivos locais que não estejam presentes no pacote.
- Resolver conflitos por política conservadora; nenhum arquivo fora da allowlist pode ser criado, substituído ou removido.

**Aplicação e recuperação:**

- Fazer preflight completo antes de qualquer escrita.
- Registrar transação em `.thoth-update/transactions/<id>/journal.json` e preservar cópias dos arquivos substituídos em `backup/`.
- Substituir atomicamente cada arquivo individual. A v1 garante atomicidade por arquivo, não atomicidade global do conjunto.
- Em rollback, remover arquivos novos criados pela transação e restaurar os arquivos substituídos.
- Manter journal recuperável após interrupção; não declarar sucesso parcial como aplicação concluída.

Estados da transação: `CREATED`, `VALIDATED`, `APPLYING`, `APPLIED`, `ROLLING_BACK`, `ROLLED_BACK`, `FAILED` e `RECOVERY_REQUIRED`.

Códigos de erro mínimos: `E_MANIFEST`, `E_HASH`, `E_PATH`, `E_PROTECTED`, `E_COMPATIBILITY`, `E_DEPENDENCY`, `E_CONFLICT`, `E_IO` e `E_ROLLBACK`.

O reprocessamento do banco permanece separado da atualização do código. O novo banco será produzido em caminho novo e validado antes de qualquer decisão sobre o banco anterior.

### 12.3. Fases UP

**UP-0 — Inventário (concluído)**

- [x] Inspecionar a estrutura atual do projeto e identificar o que constitui uma instalação executável.
- [x] Separar código, recursos distribuíveis, configurações, dependências e dados operacionais.
- [x] Identificar arquivos gerados, caches, binários locais e conteúdo que não deve entrar no pacote.
- [x] Identificar pontos de entrada CLI/GUI e requisitos de runtime.
- [x] Registrar os caminhos de instalação e os limites de escrita permitidos.

**Saída:** inventário de inclusão/exclusão registrado na seção 12.2. A revisão do gerador confirmou a árvore de assets GUI efetivamente carregada e a exclusão dos quatro `__init__.py` vazios e de `_preview.html`. O aplicador protege `data/` integralmente. A confirmação de destinos efetivos em outras plataformas permanece pendente.

**UP-1 — Contrato do pacote (definido)**

- [x] Definir formato e estrutura do pacote: ZIP v1.
- [x] Definir manifesto versionado: `thotharchive.update/v1`.
- [x] Definir cálculo e validação de hashes: SHA-256 por arquivo.
- [x] Definir compatibilidade de versão e dependências.
- [x] Definir política de caminhos, arquivos protegidos e conflitos.
- [x] Definir estados e códigos de erro do processo.

**Saída:** contrato especificado na seção 12.2. Implementação funcional permanece pendente de autorização por etapa.

**UP-2 — Núcleo de implementação (concluído)**

- [x] Implementar os módulos em blocos pequenos, respeitando o contrato.
- [x] Manter responsabilidades separadas: leitura do manifesto, política de caminhos, integridade, operações atômicas de arquivo e registro de estado.
- [x] Incluir autotestes internos nos módulos sensíveis.
- [x] Evitar dependências e abstrações que não sejam necessárias ao primeiro fluxo funcional; o núcleo usa somente a biblioteca padrão.
- [x] Manter diagnósticos úteis e resultados explícitos por códigos de erro estáveis.

**Implementação inicial:** `src/houses/update_manager/` contém leitura estrita do manifesto, validação de caminhos/allowlist, SHA-256, escrita atômica com hash esperado para substituição e journal transacional com transições de estado controladas. Os caminhos de pacote rejeitam destinos protegidos, colisões por diferença de caixa e symlinks; o journal também rejeita symlinks em sua própria árvore.

**Validação no ambiente de referência:** em Windows/Python 3.12.4, `python -m compileall -q src\\houses\\update_manager` e `python -m src.houses.update_manager.selftest` passaram. Resultados: `manifest`, `path_policy`, `sha256`, `file_ops` e `journal` — OK.

**Limites desta entrega:** não lê nem extrai ZIP, não valida o conjunto completo do pacote, não aplica atualizações e não executa rollback. Essas responsabilidades continuam nas fases UP-4 e UP-5; integração à CLI continua em UP-6.

**Saída:** núcleo modular disponível na branch `feature/update-manager-core`; autotestes internos e compilação validados no ambiente Windows de referência.

**UP-3 — Gerador (concluído e validado)**

- [x] Gerar pacote ZIP v1 a partir de uma árvore Git definida.
- [x] Aplicar regras explícitas de inclusão e exclusão.
- [x] Criar manifesto com versão do `pyproject.toml`, commit Git, runtime, dependências, tamanhos, SHA-256 e papel de cada arquivo.
- [x] Verificar a estrutura ZIP, o manifesto, os tamanhos e os hashes antes de publicar a saída.
- [x] Produzir relatório JSON da geração com inventário incluído e excluído.
- [x] Validar compilação e autotestes integrados no Windows/Python 3.12.4.
- [x] Gerar e inspecionar um pacote real do repositório.

**Implementação:** `src/houses/update_manager/generator.py`, função `generate_update_package(project_root, output_path)`. O pacote contém `manifest.json` e `payload/<caminho-relativo>`; o relatório é gravado ao lado do ZIP como `<nome>.report.json`.

**Política do gerador:** somente arquivos rastreados pelo Git; exige working tree limpa e SHA completo do commit. A allowlist permanece limitada a `src/`, `utils/`, `thirdparty/` e aos quatro arquivos de raiz definidos no contrato. Em `src/`, entram fontes Python/C/headers e, no frontend Benzaiten, HTML/CSS/JS; `utils/` e `thirdparty/` aceitam Python. Symlinks e submódulos são rejeitados. Dados, bancos, ZIM, dicionários, PatternStores, caches, testes, experimentos, binários, `autopilot.py` e `_preview.html` são excluídos. Arquivos individuais acima de 64 MiB e payload total acima de 512 MiB são recusados.

**Reprodutibilidade e integridade:** ordenação estável, timestamps ZIP fixos e compressão determinística; os arquivos são novamente conferidos durante a escrita e o ZIP é reaberto para validar manifesto, tamanho e SHA-256. O relatório identifica cada arquivo elegível excluído e a razão.

**Autotestes e validação local:** `generator_selftest.py` constrói um repositório Git sintético em diretório temporário, verifica exclusões, manifesto, relatório e igualdade de SHA-256 entre duas gerações. No Windows/Python 3.12.4, `compileall` e `python -m src.houses.update_manager.selftest` passaram com `manifest`, `path_policy`, `sha256`, `file_ops`, `journal`, `generator`, `reproducibility`, `exclusions` e `report` — todos OK.

**Geração real:** pacote gerado a partir do commit `37877eb`, com 111 arquivos, 5 exclusões, payload de 721.890 bytes e ZIP de 253.021 bytes. A revisão do relatório confirmou que quatro `__init__.py` vazios da árvore frontend são dispensáveis: os consumidores usam arquivos HTML/CSS/JS por caminho, sem import desses subpacotes. `thirdparty/installer.py` permanece incluído porque `extractor_kiwix.py` o importa no caminho legado de auto-instalação. Sua inclusão no ZIP não executa o instalador; o risco de download/extract/replace permanece uma pendência separada.

**Limites:** UP-3 somente gera e inspeciona pacotes; não aplica atualizações, instala dependências, executa rollback ou integra a CLI.

**Saída:** gerador ZIP v1 validado no ambiente-alvo e pacote real revisado na branch `feature/update-manager-core`.

**UP-4 — Validador e aplicador (concluído e validado)**

- [x] Validar estrutura ZIP, manifesto, entradas, tamanhos, CRC, hashes e limites de expansão.
- [x] Rejeitar ZIP criptografado, entradas extras/ausentes/duplicadas, symlinks e métodos de compressão não permitidos.
- [x] Verificar compatibilidade de Python, versão do projeto e dependências Python antes de escrever.
- [x] Detectar destinos protegidos, symlinks locais, colisões de caixa e conflitos de arquivos existentes.
- [x] Fazer preflight completo antes de criar journal ou alterar arquivos do projeto.
- [x] Aplicar arquivos novos ou substituições explicitamente autorizadas, usando escrita atômica por arquivo.
- [x] Registrar versão anterior/aplicada, commit, hash do pacote, ação por arquivo e estado da transação.
- [x] Preservar snapshot dos arquivos substituídos em `.thoth-update/transactions/<id>/backup/`.
- [x] Marcar transação como `RECOVERY_REQUIRED` quando a aplicação é interrompida após iniciar.

**Implementação:** `src/houses/update_manager/applicator.py` expõe `validate_update_package()` e `apply_update_package()`. O validador não altera o projeto. O aplicador repete o preflight e exige `replace_existing=True` para substituir um arquivo existente cujo hash difere do pacote; por padrão, esse caso é conflito. Arquivos já idênticos são ignorados. Dependências ausentes/incompatíveis e downgrade são rejeitados. O verificador de versões suporta especificações numéricas comuns; marcadores PEP 508 e versões não numéricas são recusados de forma fechada.

**Correção de robustez incorporada no UP-5:** o aplicador agora persiste o plano completo de arquivos no journal antes de iniciar qualquer escrita. Cada registro contém ação, hashes antigo/novo, caminho de backup e status. O plano imutável também registra quantidade e SHA-256 canônico dos registros (sem o campo mutável de status), permitindo detectar corrupção ou alteração acidental do plano. Isso fecha a janela anterior em que uma interrupção entre a substituição atômica e o registro posterior poderia deixar um arquivo alterado sem entrada no journal.

**Validação local:** no Windows/Python 3.12.4, `compileall` e `python -m src.houses.update_manager.selftest` passaram. Foram aprovados os testes de manifesto, caminhos, SHA-256, operações de arquivo, journal, gerador, reprodutibilidade, exclusões, relatório, ZIP/manifesto/hash, conflitos, aplicação, backup, arquivos inalterados, entradas extras, hash divergente, Python incompatível, destinos protegidos e preflight read-only. O pacote real gerado a partir do commit `a1aeaeb6d38ffa7a4119b84e69078063045d817d` continha 113 arquivos; o validador confirmou os 113 como inalterados.

**Limites:** UP-4 não instala dependências, não executa o instalador Kiwix, não toca em `data/` e não integra a CLI. O rollback e a recuperação transacional foram implementados na UP-5.

**Saída:** API de validação e aplicação controlada concluída e validada no Windows/Python 3.12.4, na branch `feature/update-manager-core`.

**UP-5 — Recuperação e reversibilidade (concluída e validada)**

**Objetivo:** reverter com segurança uma transação aplicada ou interrompida, sem sobrescrever alterações posteriores e sem tocar em bancos, ZIM ou dados operacionais.

- [x] Carregar journal por identificador de transação e validar formato, identidade, estado e localização.
- [x] Persistir o plano completo de arquivos antes de qualquer escrita do aplicador.
- [x] Registrar ação por arquivo, hashes anterior/novo, referência de backup e status.
- [x] Validar caminho, regularidade e SHA-256 do backup antes de restaurar.
- [x] Restaurar arquivos substituídos com escrita atômica e conferir o hash anterior.
- [x] Remover arquivos criados pela transação somente quando o hash atual ainda corresponde ao conteúdo aplicado.
- [x] Tratar arquivo já restaurado/removido como operação concluída, permitindo repetição idempotente.
- [x] Detectar alterações posteriores e interromper sem sobrescrever o conteúdo divergente.
- [x] Persistir progresso por arquivo para permitir continuação após interrupção durante rollback.
- [x] Bloquear operações concorrentes de aplicação/recuperação por lock exclusivo da instalação.
- [x] Preservar journal e backups; não apagar automaticamente transações nem locks órfãos.
- [x] Rejeitar journal UP-4 antigo em estado interrompido quando não for possível provar que o plano de arquivos está completo.
- [x] Manter a recuperação limitada a rollback; não retomar automaticamente a aplicação do pacote.

**Implementação:** `src/houses/update_manager/recovery.py` fornece `rollback_update_transaction()` e `recover_update_transaction()`. `TransactionJournal.load()` carrega e valida o journal; `OperationLock` serializa aplicação e rollback. O rollback percorre os arquivos em ordem inversa, verifica o estado atual por SHA-256 e persiste o progresso após cada arquivo. Para arquivos substituídos, aceita somente o hash antigo ou o hash novo; para arquivos criados, aceita somente ausência ou o hash aplicado. Qualquer terceiro conteúdo gera conflito e permanece intacto.

**Política para journals legados:** transações UP-4 antigas em estado `APPLIED` podem ser revertidas porque a conclusão confirma que todos os registros foram gravados. Journals antigos em estado interrompido sem `file_plan_complete` são recusados: a implementação anterior registrava cada arquivo depois da escrita e não permite provar que a lista está completa. Journals novos validam também a sequência de transições do histórico e o SHA-256 canônico do plano imutável; o campo de status por arquivo fica fora desse hash porque muda durante a aplicação e a recuperação.

**Autotestes UP-5:** `recovery_selftest.py` usa exclusivamente projetos e ZIPs temporários. Cobre rollback de substituição/criação, repetição idempotente, edição local posterior em arquivos criados e substituídos, retomada após resolução de conflito, backup ausente/corrompido e recuperação após reparo, integridade do plano persistido, janela de interrupção após replace, lock concorrente e recusa de journal legado incompleto. A validação local no Windows/Python 3.12.4 foi concluída: compilação, `recovery_selftest.py`, suíte integrada `selftest.py` e importação da API pública passaram. Os 12 testes de recuperação passaram; a suíte integrada UP-2 a UP-5 também passou. Foram usados somente projetos e pacotes temporários; nenhuma instalação real foi atualizada ou revertida.

**Limites:** não há retomada automática da aplicação, limpeza automática de locks órfãos, remoção automática de backups/journals nem integração à CLI. Um lock órfão exige inspeção manual antes de removê-lo. Em conflito ou backup inválido, o rollback para e preserva evidências; pode ser executado novamente após resolução explícita.

**Saída:** mecanismo de rollback e recuperação idempotente concluído e validado no Windows/Python 3.12.4, na branch `feature/update-manager-core`.

**UP-6 — Consolidação**

**UP-6A — Contrato de raiz e versão (concluída e validada)**

- [x] Definir a resolução de raiz por caminho explícito e validar diretório, `pyproject.toml`, nome do projeto e versão.
- [x] Recusar raiz ou `pyproject.toml` apontados por symlink.
- [x] Manter a resolução read-only; não criar diretórios nem exigir Git para identificar uma instalação.
- [x] Separar a identificação de instalação da exigência de clone Git limpo do gerador.
- [x] Definir `pyproject.toml` como fonte da versão no checkout.
- [x] Prever fallback para `importlib.metadata` em instalações wheel, onde `pyproject.toml` não é distribuído.
- [x] Eliminar a versão CLI hardcoded `2.0.0`; a versão de checkout agora é lida do metadata do projeto (`1.0.0` no estado atual).
- [x] Adicionar autotestes para raiz válida/inválida, TOML inválido, nome/versão incompatíveis, symlinks e fallback de distribuição instalada.

**Implementação:** `src/houses/update_manager/cli_support.py` expõe `resolve_project_root()`, `read_project_metadata()`, `read_project_version()` e `read_cli_version()`. `thoth_cli.py` usa `read_cli_version(PROJECT_ROOT)` para alimentar `click.version_option`. O helper suporta Python 3.10 por meio da dependência declarada `toml`, e Python 3.11+ via `tomllib`.

**Validação local:** no Windows/Python 3.12.4, `compileall`, `cli_support_selftest.py`, a suíte integrada UP-2–UP-6A e os comandos `python thoth_cli.py --version` / `thotharch --version` passaram; ambos exibiram `1.0.0`.

**Limites:** UP-6A não registra comandos `update`, não altera o fluxo de aplicação/rollback e não instala dependências.

**UP-6B — Build e validate (concluída e validada)**

- [x] Registrar o grupo `thotharch update` na CLI principal.
- [x] Implementar `update build --root ROOT --out ARQUIVO.zip`, com relatório JSON ao lado do ZIP.
- [x] Exigir raiz explícita e manter ZIP/relatório fora da árvore do projeto.
- [x] Implementar `update validate PACOTE.zip --root ROOT` como preflight somente leitura.
- [x] Exibir versão instalada/do pacote, commit, SHA-256, contagens de criação/substituição/inalterados e dependências.
- [x] Permitir `--replace-existing` somente para simular o plano de validação; isso não aplica a substituição.
- [x] Definir códigos de saída: 2 argumentos; 3 pacote/compatibilidade; 4 conflito; 5 erro operacional de I/O; 6 recuperação/lock.
- [x] Adicionar autotestes da CLI com repositórios Git, ZIPs e instalações temporários.

**Uso:**

```bat
thotharch update build --root . --out ..\thotharchive-update.zip
thotharch update validate ..\thotharchive-update.zip --root .
```

O caminho de `--out` deve ficar fora da raiz do projeto. `build` exige working tree Git limpa e não executa instalação. `validate` não grava no destino, não cria journal, não instala dependências e não executa o pacote. `--replace-existing` apenas permite inspecionar um plano que contém substituições; aplicação e confirmação pertencem à UP-6C.

**Validação local:** no Windows/Python 3.12.4, `compileall`, `cli_selftest.py`, a suíte integrada UP-2–UP-6B, geração real do ZIP e validação real do pacote passaram. O pacote de 119 arquivos retornou `criar=0`, `substituir=0`, `inalterados=119`; nenhuma alteração foi feita na instalação.

**Limites:** UP-6B não aplica pacotes, não executa rollback/recuperação e não instala dependências.


**UP-6C — Apply e confirmação (concluída e validada localmente)**

- [x] Registrar `update apply PACOTE.zip --root ROOT` na CLI.
- [x] Executar preflight completo antes de solicitar confirmação; exibir versões, commit, SHA-256 e plano de arquivos.
- [x] Exigir confirmação explícita com padrão negativo; recusa/cancelamento não cria journal nem altera a instalação.
- [x] Exigir `--replace-existing` quando o plano contiver substituições, além da confirmação explícita.
- [x] Aplicar exclusivamente pela API pública `apply_update_package()`; sem escrita direta pela CLI.
- [x] Vincular a confirmação ao relatório completo de validação, incluindo hashes anteriores dos destinos; o aplicador recalcula o plano sob lock e recusa se pacote/plano divergir.
- [x] Exibir ID da transação, journal, diretório de backup e contagens após aplicação.
- [x] Adicionar testes temporários para conflito sem autorização, cancelamento, aplicação confirmada, backup/journal e alteração do plano entre confirmação e aplicação.

**Uso:**

```bat
thotharch update apply ..\thotharchive-update.zip --root .
thotharch update apply ..\thotharchive-update.zip --root . --replace-existing
```

A segunda forma só deve ser usada quando o operador revisou os arquivos que serão substituídos. A CLI não instala dependências, não remove arquivos ausentes do pacote e não executa Kiwix installer. A transação e os backups são preservados para rollback explícito.

**Limites:** UP-6C não implementa comandos de rollback/recover na CLI; isso pertence à UP-6D. A validação local no Windows/Python 3.12.4 passou: `compileall`, `cli_selftest.py`, suíte integrada UP-2–UP-6C e ajuda do comando `update apply`.


**UP-6D — Rollback e recover (concluída e validada localmente)**

- [x] Expor `inspect_update_transaction()` como API pública somente leitura; valida formato, identidade, histórico e plano persistido do journal.
- [x] Registrar `update rollback TRANSACTION_ID --root ROOT`.
- [x] Registrar `update recover TRANSACTION_ID --root ROOT`.
- [x] Exibir estado, versões, commit, hash do pacote, contagens e arquivos afetados antes da confirmação.
- [x] Exigir confirmação explícita com padrão negativo; cancelamento não modifica journal nem arquivos.
- [x] `rollback` inicia ou repete reversão; transação já revertida é tratada idempotentemente.
- [x] `recover` aceita somente estados `ROLLING_BACK` e `RECOVERY_REQUIRED`; não retoma aplicação de pacotes.
- [x] Delegar operações às APIs públicas `rollback_update_transaction()` e `recover_update_transaction()`; lock exclusivo, validação de hashes, backups e proteção contra edições posteriores permanecem no núcleo.
- [x] Vincular a confirmação ao snapshot completo da inspeção; o journal é relido sob lock e qualquer mudança de estado/histórico/plano após a confirmação aborta a operação.
- [x] Adicionar autotestes em projetos temporários para cancelamento, rollback confirmado, idempotência, conflito pós-atualização, estado `RECOVERY_REQUIRED`, recover cancelado e retomada após resolução do conflito.

**Uso:**

```bat
thotharch update rollback TRANSACTION_ID --root .
thotharch update recover TRANSACTION_ID --root .
```

`recover` retoma exclusivamente um rollback interrompido. Não retoma nem reinicia a aplicação de um pacote. O journal e os backups não são apagados após a conclusão.

**Limites:** UP-6D não adiciona listagem automática de transações nem limpeza de backups/journals. Validação local concluída no Windows/Python 3.12.4: compilação, 10 testes CLI, suíte integrada UP-2–UP-6D e ajuda de rollback/recover passaram. Foram usados somente projetos temporários; nenhuma instalação real foi revertida.


**UP-6E — Consolidação e documentação operacional (concluída e validada localmente)**

- [x] Consolidar o procedimento operacional de build, validação, aplicação, rollback e recuperação em docs/UPDATE_MANAGER_OPERATIONS.md.
- [x] Documentar pré-condições, diretórios de transação, preservação de backups/journals, códigos de saída e limitações conhecidas.
- [x] Documentar a separação entre atualização de código e reprocessamento de bancos.
- [x] Adicionar teste de integração que importa a CLI real e verifica o registro de update e as ajudas de build/validate/apply/rollback/recover.
- [x] Ampliar cobertura de código de saída para falha operacional de I/O.
- [x] Atualizar o status de UP-6D após a validação local fornecida pelo mantenedor.

**Validação local:** no Windows/Python 3.12.4, `git pull`, `compileall`, `cli_selftest.py`, a suíte integrada `selftest.py` e `thotharch update --help` passaram. Os 11 testes CLI e os testes integrados UP-2–UP-6E passaram. Nenhuma instalação real foi atualizada ou revertida.

**Saída:** consolidação e documentação operacional concluídas e validadas localmente no Windows/Python 3.12.4.

**UP-6F — Endurecimento após revisão estática (implementada; validação local pendente)**

**Objetivo:** corrigir divergências entre política de geração e aplicação, comparação de versões numéricas e tratamento de journals estruturalmente inválidos, sem ampliar o escopo funcional do Update Manager.

- [x] Centralizar a política de arquivos do pacote v1 em `paths.py`, incluindo extensões e diretórios autorizados/protegidos.
- [x] Aplicar a mesma política ao parser do manifesto, ao gerador e ao resolvedor de destinos do aplicador/rollback.
- [x] Rejeitar ZIPs artesanais com binários ou extensões não inventariadas, independentemente do gerador oficial.
- [x] Normalizar zeros finais na comparação de versões numéricas (`1.0` equivalente a `1.0.0`).
- [x] Corrigir o limite superior do operador compatível `~=` preservando a precisão da versão declarada.
- [x] Preservar a precisão dos segmentos em wildcards `==X.Y.*` e `!=X.Y.*`.
- [x] Validar que todos os registros do plano são objetos antes de calcular sua identidade no journal.
- [x] Adicionar regressões para extensões não permitidas, arquivos raiz autorizados, comparações/operador `~=`, wildcards e journal malformado.
- [x] Documentar a política e o escopo de versões numéricas no manual operacional.

**Arquivos principais:** `paths.py`, `manifest.py`, `generator.py`, `applicator.py`, `recovery.py`, `applicator_selftest.py`, `recovery_selftest.py` e `docs/UPDATE_MANAGER_OPERATIONS.md`.

**Limites:** versões PEP 440 com pré-lançamentos, epochs, versões locais e marcadores de dependência continuam fora do escopo; o verificador permanece fail-closed para esses formatos. Não foi executado apply/rollback em instalação real.

**Validação local pendente:** atualizar a branch e executar `compileall`, `applicator_selftest.py`, `recovery_selftest.py` e a suíte integrada `selftest.py` no Windows/Python 3.12.4. Os testes usam somente ZIPs e diretórios temporários.

**Saída geral de UP-6:** UP-6A a UP-6E concluídas e validadas localmente; UP-6F implementada, aguardando validação local.

### 12.4. Autotestes internos durante UP

Os módulos deverão conter verificações pequenas e direcionadas para localizar defeitos de malha fina. Exemplos:

- leitura e validação de manifesto em memória ou diretório temporário;
- cálculo e comparação de hashes;
- normalização e rejeição de caminhos inseguros;
- leitura e escrita em diretórios temporários;
- detecção de arquivos ausentes, extras ou divergentes;
- verificação de dependências e compatibilidade;
- simulação de estados do aplicador e de falhas controladas;
- verificação de que arquivos protegidos permanecem intocados.

Esses autotestes não substituem a testagem formal TP. Devem ser rápidos, localizados e não destrutivos por padrão.


### 12.5. Pendências de implementação e regras de autorização

1. Confirmar os destinos efetivos de instalação em cada plataforma além do ambiente Windows de referência.
2. Reavaliar `thirdparty/installer.py` e validar releases/artefatos de `kiwix-tools` e `openzim/zim-tools` antes de decidir a integração de `zimdump`.
3. Resolver a política de configuração local somente para arquivos que venham a ser incluídos; preservar configurações não controladas pelo projeto.
4. Limites de tamanho do ZIP, expansão total, tamanho por arquivo e quantidade de entradas foram implementados e validados em UP-3/UP-4.
5. UP-5 concluída e validada localmente no Windows/Python 3.12.4; falta a revisão consolidada do diff antes da testagem formal TP.
6. Confirmar dependências e requisitos externos em cada plataforma alvo; não presumir disponibilidade de WebView2, Doxoade/Benzaiten ou toolchains nativas.

UP-0 e UP-1 não autorizam alterações funcionais. UP-2 em diante exigem autorização específica e revisão do diff. Nenhuma implementação poderá escrever em `data/` ou executar reprocessamento de banco como efeito colateral da atualização.

---

## 13. Frente TP — Pacote de testes integrado

**Status:** Planejamento aprovado; execução formal posterior à implementação e consolidação de UP.  
**Objetivo:** validar o pacote completo e o fluxo de atualização em ambiente isolado, depois que os patches estiverem implementados e consolidados.

### 13.1. Política de testagem

A suíte formal não será executada obrigatoriamente após cada patch individual. O fluxo será:

implementação em blocos → autotestes internos → consolidação dos patches → primeiro pacote → testagem integrada TP → correções localizadas

Durante a implementação, permanecem permitidas verificações estruturais baratas, como compilação, importação e lint direcionado, quando ajudarem a detectar erros imediatos sem interromper desnecessariamente o fluxo.

A testagem formal deverá avaliar um conjunto coerente de alterações. Se houver falha, o diagnóstico será direcionado ao módulo ou à integração responsável; não será necessário reiniciar indiscriminadamente todo o ciclo.

### 13.2. Fases TP

**TP-0 — Preparação do ambiente isolado**

- [ ] Criar diretório de instalação temporário.
- [ ] Registrar versão inicial e conteúdo do ambiente.
- [ ] Garantir que nenhum teste aponte para dados operacionais reais.
- [ ] Preparar arquivos de fixture para simular instalação e atualização.

**TP-1 — Estrutura e integridade do pacote**

- [ ] Conferir estrutura e manifesto.
- [ ] Conferir hashes e inventário de arquivos.
- [ ] Testar arquivo ausente, extra, alterado e duplicado.
- [ ] Testar pacote incompleto ou incompatível.

**TP-2 — Instalação e atualização**

- [ ] Aplicar pacote em instalação temporária vazia.
- [ ] Atualizar uma instalação temporária já existente.
- [ ] Verificar arquivos, versões e registros após a aplicação.
- [ ] Testar conflitos e destinos protegidos.

**TP-3 — Segurança e integridade**

- [ ] Testar traversal, caminhos absolutos e links que escapem da raiz permitida.
- [ ] Testar hash divergente e manifesto inválido.
- [ ] Confirmar que dados operacionais e bancos não são sobrescritos.
- [ ] Confirmar que falhas impeditivas não resultam em sucesso aparente.

**TP-4 — Recuperação**

- [ ] Aplicar uma atualização e executar rollback.
- [ ] Comparar o estado recuperado com a versão anterior.
- [ ] Simular interrupção e falhas controladas.
- [ ] Confirmar preservação dos dados externos ao pacote.

**TP-5 — Regressão do projeto**

- [ ] Verificar imports e inicialização.
- [ ] Verificar CLI e comandos principais.
- [ ] Verificar inicialização da GUI.
- [ ] Verificar pipeline, codec e pesquisa com fixtures ou banco temporário.
- [ ] Verificar dependências e recursos exigidos pela versão.
- [ ] Confirmar que o reprocessamento do banco permanece separado da atualização do código.

**TP-6 — Diagnóstico e correções**

- [ ] Usar os autotestes internos para localizar falhas de malha fina.
- [ ] Registrar módulo, operação, condição, resultado esperado e resultado observado.
- [ ] Corrigir os pontos identificados em patches localizados.
- [ ] Reexecutar os casos afetados e a regressão pertinente.

**TP-7 — Consolidação**

- [ ] Confirmar os critérios de aceitação.
- [ ] Revisar logs, códigos de saída e mensagens.
- [ ] Documentar limitações conhecidas.
- [ ] Registrar o procedimento operacional de atualização e recuperação.
- [ ] Encerrar a frente somente após revisão dos resultados.

### 13.3. Critérios de aceitação

A frente UP/TP será considerada concluída quando:

1. O pacote for reproduzível e possuir manifesto versionado.
2. A validação de integridade ocorrer antes da aplicação.
3. Caminhos inseguros e destinos protegidos forem rejeitados.
4. A atualização preservar dados operacionais e bancos.
5. A versão anterior do código puder ser recuperada.
6. Falhas forem registradas sem sucesso aparente.
7. O fluxo principal funcionar em ambiente temporário isolado.
8. CLI, GUI e componentes centrais passarem pela regressão definida.
9. O procedimento de reprocessamento do banco estiver claramente separado da atualização do código.

### 13.4. Limites e autorização

Esta seção autoriza o planejamento e a preparação da frente, não a alteração funcional automática do projeto. A implementação deverá respeitar o fluxo operacional acordado e as revisões necessárias.

Nenhum teste desta frente deverá indexar, reprocessar, migrar, otimizar ou sobrescrever bancos reais. O banco novo será produzido em operação separada e validado antes que o banco anterior seja considerado dispensável.
