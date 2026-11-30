# BLITZPLAN — Manutenção do Thotharchive
# docs/BLITZPLAN_MANUTENCAO_2026-11.md

**Projeto:** Thotharchive / Doxarchives  
**Branch de trabalho:** `amaranth`  
**Baseline:** `fcd6c50` — Alfa 1044 (+196 arquivos), 2026-11-29  
**Ambiente de referência:** Bluebaby, Windows 10 build 26300, Python 3.12.4  
**Protocolo:** ProDeNov (documento de referência fornecido pelo mantenedor)  
**Estado:** Planejamento registrado; Fase 0 iniciada; nenhuma correção funcional autorizada nesta fase.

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

1. **Indexação destrutiva:** em `thoth_cli.py`, comando `index`, se o caminho informado já existe, o código executa `Path(db).unlink()` sem confirmação, backup ou opção de substituição explícita. É risco alto de perda de dados.
2. **Banco padrão da GUI divergente:** `thoth_cli.py` define o padrão do comando GUI como `data/thoth_zstd_v8.db`; `ThothWindow` também define esse caminho como `_DEFAULT_DB`. O banco recém-indexado e usado na CLI é `data/thoth.db`. A divergência explica a necessidade de passar `--db` explicitamente e pode criar confusão de acervo.
3. **Descoberta de múltiplos bancos:** a documentação de `ThothWindow` declara busca em todos os bancos `data/*.db`. A descoberta precisa distinguir banco válido de arquivo SQLite vazio/incompleto e reportar claramente cada banco ignorado.
4. **Tratamento de erros de busca:** `NexusSearcher.search` captura `sqlite3.OperationalError`, imprime mensagem e retorna lista vazia. Isso pode tornar erro estrutural indistinguível de ausência legítima de resultados para consumidores superiores.
5. **Snippet CLI:** `NexusSearcher._create_dynamic_snippet` procura a string inteira da consulta no texto descomprimido. Consultas com múltiplos termos, acentos, normalização ou tokenização podem localizar resultados FTS mas não centralizar o snippet no termo esperado. Verificar com casos reproduzíveis antes de alterar.
6. **Métrica de compressão:** o tamanho total do DB inclui FTS, índices, páginas e overhead; não deve ser comparado diretamente ao tamanho do ZIM como se fosse somente conteúdo comprimido. Medir separadamente conteúdo bruto, BLOB comprimido, FTS e overhead.
7. **Acelerador nativo:** o aviso procura `text_processor.dll`, enquanto o comando de build reportou `text_processor.exe`. Rastrear configuração, artefatos e carregador; não reconstruir nem mover binários por tentativa.

## 3. Complexidade ProDeNov

| Dimensão | Avaliação inicial | Motivo |
|---|---|---|
| Third-party | Média | Python 3.12, libzim, Zstandard, SQLite/FTS5, WebView2/Benzaiten e acelerador C |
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

- Branch de trabalho: `amaranth`; não alterar `master`, `main` ou a branch de backup.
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
