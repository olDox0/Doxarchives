# Cruzamento geográfico de fontes públicas (CLI) — Design

Data: 2026-12-21
Status: aprovado em 2026-12-21 pelo responsável, para um protótipo interno. Fonte principal:
CEMPRE/IBGE (dados agregados, com atribuição). Escopo revisado em 2026-12-21: a Receita Federal está fora do escopo porque
os termos de uso não permitem a reprodução nem a transformação dos dados sem autorização.
Só entram fontes cuja licença permita o uso. Implementação e testes ficam para a próxima rodada.
Objetivo da pesquisa: medir a viabilidade de usar dados de empresas e afins para agregação
interna (uso não público).
Base: `globe_prototype/2026.12.20_fontes_publicas_cruzamento_geografico.md`

## 1. Intenção

Permitir consultas como "metalurgia São Paulo" no terminal do Thoth e obter a contagem de
estabelecimentos por município, cruzando fontes públicas pela chave IBGE. O mapa (globo) fica
para uma rodada posterior, quando a saída do terminal estiver validada.

Motivo da escolha pelo CLI: desenvolvimento rápido. A junção, a classificação CNAE e a
normalização podem ser validadas sem mexer na GUI Benzaiten.

## 2. Objetivos

- Avaliar, por fonte, se a licença permite o uso interno pretendido, e registrar o resultado.
- Carregar, para SP (UF 35), as fontes aprovadas na avaliação, com código oficial de município.
- Carregar as malhas de UF e município do IBGE, se o termo permitir.
- Consultar por termo de atividade (ex.: "metalurgia") e UF, e exibir contagem por município.
- Exibir, em toda saída, a fonte e a licença de cada conjunto usado.

## 3. Não objetivos

- Mapa, globo ou qualquer alteração na GUI Benzaiten.
- RAIS, Comex Stat, JUCESP, SIGMINE nesta rodada (entram depois, cada um com a própria licença).
- Geocodificação de endereço. CNPJ não traz coordenada; o menor nível é o município.
- Versionar qualquer dado no repositório.
- Uso comercial.

## 4. Anti-objetivos

- Exibir registro sem `fonte` e `licenca`.
- Misturar o banco de cruzamento com os bancos ZIM de artigos (são domínios diferentes).

## 5. Restrições

- **Licença (regra geral):** nenhuma fonte entra sem licença que permita o uso interno. Os
  termos da Receita Federal proíbem reprodução sem autorização prévia e não permitem
  transformação, então a Receita está fora. Dados pessoais (ex.: nome de MEI) exigem análise
  de LGPD antes de qualquer uso.
- **Chave:** código IBGE de município (7 dígitos). Coordenada nunca é chave.
- **Tamanho:** a base de estabelecimentos é grande. A ingestão filtra por UF (35) e por CNAE
  antes de gravar.
- **Dados fora do git:** tudo em `data/` (ignorado), com data de download e hash.

## 6. Abordagens consideradas

1. **Banco SQLite separado de cruzamento (escolhida).** Um arquivo `data/geo/cruzamento.db`,
   com tabelas de estabelecimentos, municípios e CNAE. Simples de consultar com SQL e isolado
   dos ZIMs. Trade-off: mais um banco para gerenciar.
2. **Reaproveitar o modelo federado Hades.** Cada fonte como um "Hades" de artigos. Descartada:
   o modelo é de texto livre e não serve para junção por código.
3. **Consulta direta nos CSVs da Receita, sem banco.** Descartada: lenta a cada consulta e sem
   índice por CNAE e município.

## 7. Design

### 7.1 Ingestão (`geo/ingest/`)
- `ibge_malhas.py`: lê a tabela de municípios e UFs do IBGE, com código e nome (só se o termo
  BC250 permitir o uso).
- `receita_cnpj.py`: **removido do escopo** até licença explícita. Não implementar.
- `cempre_ibge.py` (**nova alternativa, dados agregados**): lê as tabelas do Cadastro Central de
  Empresas (CEMPRE, IBGE, referência 2024): número de empresas por divisão CNAE em nível
  Brasil e UF, e unidades locais por divisão nas capitais (inclui São Paulo). Não traz registros
  individuais, então não há dado pessoal. Sem licença explícita; o único termo é o genérico do
  portal. Confirmar antes de usar.
- `ibge_cnae.py`: lê a tabela CNAE 2.3 e grava as subclasses das divisões 24 e 25.
- Cada ingestão grava em `fontes`: nome, URL, data de download, hash SHA-256, licença.

### 7.2 Esquema (`data/geo/cruzamento.db`)
- `fontes(id, nome, url, baixado_em, sha256, licenca)`
- `municipios(codigo_ibge, nome, uf_ibge)`
- `cnae(codigo, descricao, divisao)`
- `estabelecimentos(cnpj_basico, cnpj_ordem, nome, cnae, uf_ibge, municipio_ibge, fonte_id)`
- Índices: `(uf_ibge, cnae)` e `(municipio_ibge)`.

### 7.3 Consulta (`geo/consulta.py`)
- Termo → CNAE: tabela explícita (ex.: "metalurgia" → divisão 24; 25 entra só se confirmada).
  Sem busca textual livre sobre o nome da empresa nesta rodada.
- Filtro: `uf_ibge = 35` e `cnae` na lista.
- Saída: total, contagem por município (ordem decrescente) e a linha de fonte/licença.

### 7.4 Comando CLI
- `thoth geo <termo> --uf SP [--top N]`, acrescentado ao `thoth_cli.py` existente.
- Exemplo de saída:
  ```
  metalurgia · SP · CNAE 24 · 1.234 estabelecimentos
  Município           Estabelecimentos
  São Paulo (3550308)            800
  Guarulhos (3518800)             90
  Fontes: Receita Federal CNPJ (licença: a confirmar); IBGE malhas
  ```

### 7.5 Dados para o globo (depois)
- A saída do CLI já produz a contagem por município, que pode virar o JSON do globo mais tarde.

## 8. O que fica para o builder

- Formato exato dos arquivos da Receita (layout e separador) e do IBGE.
- Estrutura do `thoth_cli.py` para acrescentar o subcomando.
- Escolha de testes (serão feitos depois, conforme pedido).

## 9. Pendências de decisão

- **Receita Federal:** fora do escopo. Reavaliar só se houver autorização por escrito do órgão.
- **Licença do IBGE (malhas e CNAE):** confirmar o termo BC250 e a licença da tabela CNAE.
- **Demais fontes candidatas** (Base dos Dados, OSM, Wikidata, RAIS, JUCESP): avaliar uma a uma
  antes de qualquer ingestão. Ver o registro de licenças da pesquisa.
