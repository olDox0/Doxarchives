# Cruzamento geográfico (CLI) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Um comando `thoth geo TERMO --uf SP` que conta estabelecimentos por município a partir de dados agregados do CEMPRE/IBGE, com fonte e licença em cada saída.

**Architecture:** Pacote novo `src/houses/geo_cruzamento/` com esquema SQLite próprio em `data/geo/cruzamento.db` (fora do git), ingestão de uma tabela agregada do CEMPRE, mapeamento de termo para divisão CNAE e um subcomando `click` registrado em `thoth_cli.py`. Sem registros individuais de empresas.

**Tech Stack:** Python 3.11+, `sqlite3` (biblioteca padrão), `click` (já usado em `thoth_cli.py`), `openpyxl` para ler o XLSX do IBGE, `pytest` para os testes.

**Spec:** `docs/superpowers/specs/2026-12-21-cruzamento-geografico-cli-design.md`

## Global Constraints

- Fonte principal: CEMPRE/IBGE, referência 2024. Não usar dados da Receita Federal.
- Dados agregados apenas: nenhuma tabela guarda CNPJ, razão social ou registro individual.
- Toda saída do comando mostra a fonte e a atribuição: `Fonte: IBGE/CEMPRE (2024)`.
- Só a UF 35 (SP) responde a consultas nesta rodada; outras UFs retornam erro claro.
- Caminho do banco: `data/geo/cruzamento.db`; a pasta `data/geo/` entra no `.gitignore`.
- Testes são escritos agora e executados quando o usuário pedir.

## Review Focus

1. Termo fora do mapeamento (ex.: "siderurgia") deve dar erro listando os termos aceitos, não zero.
2. Município que não é capital deve dizer "sem dado municipal no CEMPRE", não "0 empresas".
3. Banco vazio ou inexistente deve pedir a ingestão, não quebrar com traceback.
4. UF diferente de SP deve retornar erro explícito, não resultado parcial.
5. Ingerir o mesmo arquivo duas vezes não pode duplicar linhas (idempotência por hash).

## Interfaces entre tarefas

Todas as tarefas usam estes nomes e tipos exatamente:

- `schema.abrir(caminho: Path) -> sqlite3.Connection`
- `termos.divisoes_para_termo(termo: str) -> tuple[str, ...]` (levanta `TermoDesconhecido`)
- `ingest.ingerir_cempre(conn, caminho_xlsx: Path, referencia: int) -> IngestaoResultado`
- `consulta.contar_por_municipio(conn, termo: str, uf: str, top: int) -> ResultadoConsulta`
- `ResultadoConsulta`: `total: int`, `itens: list[tuple[str, int]]` (nome do município, contagem), `sem_dado_municipal: bool`, `fonte: str`

---

### Task 1: Esquema do banco

**Files:**
- Create: `src/houses/geo_cruzamento/__init__.py`
- Create: `src/houses/geo_cruzamento/schema.py`
- Test: `tests/test_geo_schema.py`

**Interfaces:**
- Produces: `schema.abrir(caminho) -> sqlite3.Connection`; cria as tabelas `fontes(id, nome, url, baixado_em, sha256, licenca)`, `municipios(codigo_ibge, nome, uf_ibge)`, `cnae(codigo, descricao, divisao)` e `cempre_unidades(nivel, codigo_ibge, divisao, unidades, pessoal, fonte_id)`.

- [ ] **Step 1: Write the failing test**

```python
def test_abrir_cria_tabelas(tmp_path):
    conn = schema.abrir(tmp_path / "c.db")
    tabelas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"fontes", "municipios", "cnae", "cempre_unidades"} <= tabelas
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_geo_schema.py -v`
Expected: FAIL com `ModuleNotFoundError` ou `AttributeError`.

- [ ] **Step 3: Implement `abrir`**

Em `schema.py`, `abrir` cria a pasta pai, abre a conexão e executa os `CREATE TABLE IF NOT EXISTS` das quatro tabelas. Índice `(nivel, divisao)` em `cempre_unidades`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_geo_schema.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/houses/geo_cruzamento/__init__.py src/houses/geo_cruzamento/schema.py tests/test_geo_schema.py
git commit -m "add geo cruzamento schema"
```

---

### Task 2: Mapeamento de termo para divisão CNAE

**Files:**
- Create: `src/houses/geo_cruzamento/termos.py`
- Test: `tests/test_geo_termos.py`

**Interfaces:**
- Consumes: nada.
- Produces: `termos.divisoes_para_termo(termo) -> tuple[str, ...]`; `termos.TermoDesconhecido(Exception)`; `termos.TERMOS_ACEITOS: tuple[str, ...]`.

- [ ] **Step 1: Write the failing test**

```python
def test_metalurgia_mapeia_para_divisao_24():
    assert termos.divisoes_para_termo("metalurgia") == ("24",)

def test_termo_desconhecido_levanta_erro():
    with pytest.raises(termos.TermoDesconhecido) as e:
        termos.divisoes_para_termo("siderurgia")
    assert "metalurgia" in str(e.value)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_geo_termos.py -v`
Expected: FAIL (módulo não existe).

- [ ] **Step 3: Implement the mapping**

Tabela `_MAPA = {"metalurgia": ("24",)}`. A divisão 25 não entra nesta rodada (decisão do design, seção 3). Termo normalizado com `strip().lower()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_geo_termos.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/houses/geo_cruzamento/termos.py tests/test_geo_termos.py
git commit -m "add cnae term mapping"
```

---

### Task 3: Ingestão do CEMPRE

**Files:**
- Create: `src/houses/geo_cruzamento/ingest.py`
- Test: `tests/test_geo_ingest.py`

**Interfaces:**
- Consumes: `schema.abrir` (Task 1).
- Produces: `ingest.ingerir_cempre(conn, caminho_xlsx, referencia) -> IngestaoResultado` com `linhas: int`, `ja_existia: bool`.

Regras que o implementador não pode decidir sozinho:
- Registra em `fontes` com `nome="IBGE/CEMPRE"`, `url` oficial do FTP do CEMPRE, `licenca="sem licença explícita; termo genérico do portal; uso interno com atribuição"`, `sha256` do arquivo.
- Se o `sha256` já existe em `fontes`, não grava de novo e retorna `ja_existia=True`.
- Lê apenas `Tab_8` (unidades locais por município das capitais × divisão), com `nivel="municipio"`, e `Tab_5` a `Tab_7` (UF), com `nivel="uf"`. Os nomes das abas devem ser confirmados no arquivo baixado, na primeira execução do teste de integração.

- [ ] **Step 1: Write the failing test**

```python
def test_ingestao_idempotente(tmp_path, fixture_cempre_xlsx):
    conn = schema.abrir(tmp_path / "c.db")
    r1 = ingest.ingerir_cempre(conn, fixture_cempre_xlsx, 2024)
    r2 = ingest.ingerir_cempre(conn, fixture_cempre_xlsx, 2024)
    assert r1.ja_existia is False
    assert r2.ja_existia is True
    assert conn.execute("SELECT COUNT(*) FROM cempre_unidades").fetchone()[0] == r1.linhas
```

`fixture_cempre_xlsx` é um XLSX pequeno gerado no teste com `openpyxl`, com a aba `Tab_8` contendo cabeçalho `Município, Divisão, Unidades locais, Pessoal total` e duas linhas, uma delas `São Paulo (3550308), 24, 800, 9000`.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_geo_ingest.py -v`
Expected: FAIL (`ingest` não existe).

- [ ] **Step 3: Implement `ingerir_cempre`**

Calcula o SHA-256 do arquivo em blocos de 64 KiB. Abre o XLSX com `openpyxl` em modo somente leitura. Extrai o código IBGE do município entre parênteses. Insere em lote dentro de uma transação.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_geo_ingest.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/houses/geo_cruzamento/ingest.py tests/test_geo_ingest.py
git commit -m "add cempre ingestion with idempotency"
```

---

### Task 4: Consulta por município

**Files:**
- Create: `src/houses/geo_cruzamento/consulta.py`
- Test: `tests/test_geo_consulta.py`

**Interfaces:**
- Consumes: `termos.divisoes_para_termo` (Task 2), `schema.abrir` e a tabela `cempre_unidades` (Tasks 1 e 3).
- Produces: `consulta.contar_por_municipio(conn, termo, uf, top) -> ResultadoConsulta`; `consulta.UFNaoSuportada(Exception)`; `consulta.BancoVazio(Exception)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_conta_sao_paulo_para_metalurgia(banco_com_fixture):
    r = consulta.contar_por_municipio(banco_com_fixture, "metalurgia", "SP", top=10)
    assert r.total == 800
    assert r.itens[0] == ("São Paulo", 800)
    assert r.sem_dado_municipal is False

def test_municipio_sem_dado_nao_retorna_zero(banco_com_fixture):
    r = consulta.contar_por_municipio(banco_com_fixture, "metalurgia", "SP", top=10)
    assert "Campinas" not in [n for n, _ in r.itens]
    assert r.sem_dado_municipal is True

def test_uf_fora_de_sp_levanta_erro(banco_com_fixture):
    with pytest.raises(consulta.UFNaoSuportada):
        consulta.contar_por_municipio(banco_com_fixture, "metalurgia", "RJ", top=10)

def test_banco_vazio_levanta_erro(tmp_path):
    conn = schema.abrir(tmp_path / "vazio.db")
    with pytest.raises(consulta.BancoVazio):
        consulta.contar_por_municipio(conn, "metalurgia", "SP", top=10)
```

`banco_com_fixture` é um fixture pytest que abre o banco em `tmp_path` e chama `ingest.ingerir_cempre` com o XLSX da Task 3.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_geo_consulta.py -v`
Expected: FAIL (`consulta` não existe).

- [ ] **Step 3: Implement `contar_por_municipio`**

Ordem das verificações: UF (`"SP"` ou `"35"` apenas), banco não vazio, termo via `divisoes_para_termo`. Consulta `cempre_unidades` com `nivel="municipio"` e `divisao IN (...)`, ordenado por `unidades` decrescente, limitado por `top`. `sem_dado_municipal` é verdadeiro quando o município pedido não aparece na tabela. `fonte` vem de `fontes.nome` e `fontes.licenca`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_geo_consulta.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/houses/geo_cruzamento/consulta.py tests/test_geo_consulta.py
git commit -m "add municipality query with coverage flags"
```

---

### Task 5: Comando `thoth geo`

**Files:**
- Create: `src/houses/geo_cruzamento/cli.py`
- Modify: `thoth_cli.py` (registrar o grupo, junto de `register_update_commands`)
- Modify: `.gitignore` (adicionar `data/geo/`)
- Test: `tests/test_geo_cli.py`

**Interfaces:**
- Consumes: `consulta.contar_por_municipio` (Task 4), `termos.TermoDesconhecido`, `consulta.UFNaoSuportada`, `consulta.BancoVazio`.
- Produces: `cli.geo` (grupo click), comando `geo TERMO --uf [SP] --top [10]`.

Formato de saída exigido:

```
metalurgia · SP · CNAE 24 · 800 estabelecimentos (unidades locais)
Município        Unidades
São Paulo             800
Fonte: IBGE/CEMPRE (2024). Sem licença explícita; uso interno com atribuição.
```

Quando `sem_dado_municipal` for verdadeiro, acrescentar a linha: `Município sem dado municipal no CEMPRE (apenas capitais são publicadas).`

Erros: `TermoDesconhecido`, `UFNaoSuportada` e `BancoVazio` viram mensagem de uma linha com `click.echo(..., err=True)` e `sys.exit(1)`.

- [ ] **Step 1: Write the failing test**

```python
from click.testing import CliRunner

def test_comando_geo_imprime_fonte(banco_com_fixture_path, monkeypatch):
    runner = CliRunner()
    r = runner.invoke(cli.geo, ["metalurgia", "--uf", "SP", "--top", "5"], env={"THOTH_GEO_DB": str(banco_com_fixture_path)})
    assert r.exit_code == 0
    assert "Fonte: IBGE/CEMPRE (2024)" in r.output
    assert "São Paulo" in r.output
```

Use `THOTH_GEO_DB` como variável de ambiente para apontar o banco; o padrão é `data/geo/cruzamento.db` relativo ao `PROJECT_ROOT`.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_geo_cli.py -v`
Expected: FAIL (`cli.geo` não existe).

- [ ] **Step 3: Implement the group and register it**

Em `cli.py`, `@click.command("geo")` com argumento `termo` e opções `--uf` (padrão `SP`) e `--top` (padrão `10`). Em `thoth_cli.py`, após o `register_update_commands`, adicionar `cli.add_command(geo_cruzamento_cli.geo)` com o import local. No `.gitignore`, adicionar a linha `data/geo/` junto das outras entradas de `data/`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_geo_cli.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/houses/geo_cruzamento/cli.py thoth_cli.py .gitignore tests/test_geo_cli.py
git commit -m "add thoth geo command with source attribution"
```

---

### Task 6: Registro de fonte e documentação

**Files:**
- Modify: `docs/intern_registry.md` (decisão de fonte: CEMPRE aprovado para protótipo; Receita fora do escopo)
- Modify: `globe_prototype/README.md` (atualizar a seção "Fontes de dados": CEMPRE como fonte, com a atribuição exigida)

**Interfaces:**
- Consumes: nada.
- Produces: texto de registro. Não há código.

- [ ] **Step 1: Atualizar o registro de decisões**

Acrescentar em `docs/intern_registry.md` uma entrada datada de 2026-12-21: fonte CEMPRE/IBGE aprovada para protótipo interno; Receita Federal excluída por termos de uso; referência ao design em `docs/superpowers/specs/2026-12-21-cruzamento-geografico-cli-design.md`.

- [ ] **Step 2: Atualizar o README**

Na seção "Fontes de dados (não versionadas)", trocar a entrada da Receita e do MTE pela entrada do CEMPRE com a atribuição: `Fonte: IBGE/CEMPRE (2024)`.

- [ ] **Step 3: Verificar**

Run: `grep -n "CEMPRE" docs/intern_registry.md globe_prototype/README.md`
Expected: uma ocorrência em cada arquivo.

- [ ] **Step 4: Commit**

```bash
git add docs/intern_registry.md globe_prototype/README.md
git commit -m "record cempre as approved source for the prototype"
```

---

## Self-Review

**1. Cobertura do design:** seção 2 (objetivos) cobre as tarefas 1 a 5; seção 7.1 (ingestão) cobre a tarefa 3; 7.2 (esquema) a tarefa 1; 7.3 (consulta) a tarefa 4; 7.4 (CLI) a tarefa 5; atribuição e registro, a tarefa 6. Receita excluída (seção 3 e 9 do design).

**2. Passos:** cada passo tem uma ação verificável. Os nomes exatos das abas do XLSX do IBGE (`Tab_5` a `Tab_8`) não foram confirmados no arquivo; o implementador deve confirmar no primeiro download, como indicado na tarefa 3.

**3. Consistência de tipos:** `ResultadoConsulta`, `IngestaoResultado` e as exceções têm os mesmos nomes na seção de interfaces e nas tarefas.

**4. Review Focus:** cada linha tem teste: termo desconhecido (tarefa 2), município sem dado (tarefa 4), banco vazio (tarefa 4), UF fora de SP (tarefa 4), idempotência (tarefa 3).

---

Plano salvo em `docs/superpowers/plans/2026-12-21-cruzamento-geografico-cli.md`, no clone local, sem commit. Peço que você revise.

Como a execução precisa de um método, há duas opções:

- **Subagent-driven:** um subagente novo implementa cada tarefa e um revisor checa antes da próxima. Mais rigor, mais custo.
- **Native:** eu implemento todas as tarefas nesta sessão e um revisor olha o branch no fim. Mais barato e rápido.

Recomendo **Native**. São seis tarefas pequenas e encadeadas, com interfaces já definidas no plano, e o custo de um erro aqui é baixo, porque é um protótipo. Você confirma o plano e o método?

