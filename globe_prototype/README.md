# Protótipo do globo (globe.gl)

Protótipo isolado para testar visualização de pontos em globo, com estética CRT e baixo custo.

## Conteúdo
- `libs/globe.gl.min.js`: globe.gl 2.33.0 (MIT), autocontido (inclui three.js). Licença em `libs/globe.gl.LICENSE`.
- `index.html`: página de teste. Carrega `data/sample_points.json` e aplica o objeto `CONFIG`.
- `data/countries-110m.geo.json`: fronteiras de países (world-atlas 2.0.2, ISC/public domain, escala 110m), convertidas para GeoJSON. Licença em `data/world-atlas.LICENSE`.
- `data/sample_points.json`: 3 pontos de exemplo. `kind` marca coordenada direta ou aproximada.

## Como testar
    cd globe_prototype
    python -m http.server 8000
Abra http://localhost:8000

## Medição de desempenho
Abra `http://localhost:8000/?probe=N` (ex.: `?probe=1000`, `?probe=5000`, `?probe=20000`) e veja o console (F12), linhas com `[PROBE]`. Cada execução gera pontos aleatórios e mede FPS por 5 s. Recarregue a página entre as medições.

## Calibração (pontos de partida)
- `pointRadius`, `pointAltitude`: legibilidade dos pontos.
- `autoRotateSpeed`: 0 para desligar.
- `pixelRatioCap`: 0.75 (padrão atual) reduz pixels e custo de GPU.
- `antialias`: false (padrão atual) reduz custo de renderização.
- `countryBorder`: cor da borda dos países (branca por padrão).
- Escala de pontos: testar com 1k, 5k e 20k pontos e medir FPS no navegador.

## Pendências para a integração
- Ligação com o backend (endpoint por bbox ou JSON por região).
- Origem da coordenada: P625 direta, ou aproximada por P17/P131 (campo `kind`).
- Fonte pixel local para o tema CRT (ainda não incluída).

## Créditos e licenças
Agradecimento aos autores dos projetos usados neste protótipo:
- **globe.gl** 2.33.0, por Vasco Asturiano (MIT). https://github.com/vasturiano/globe.gl
- **three.js**, incluído no build do globe.gl (MIT). https://github.com/mrdoob/three.js
- **world-atlas** 2.0.2, por Michael Bostock e colaboradores (ISC). https://github.com/topojson/world-atlas
- **topojson-client** (ISC), usado para converter a topologia em GeoJSON. https://github.com/topojson/topojson-client

Versões, hashes e licenças estão em `thirdparty.toml`. Verificação: `python tests/check_thirdparty.py`.

## Fontes de dados (não versionadas)
Os dados abaixo são usados pelo projeto, mas não estão neste repositório. Cada conjunto é baixado localmente para `data/` (fora do git), com data de download e hash registrados. O projeto não tem fins comerciais.

- **IBGE/CEMPRE (Cadastro Central de Empresas, referência 2024)**: unidades locais por divisão CNAE, em nível de capitais. Dados agregados, sem registros individuais. Fonte: IBGE/CEMPRE (2024). Sem licença explícita; uso interno com atribuição.
- **IBGE (malhas territoriais)**: contornos de UF e município. Termo BC250: uso em projetos de trabalho, com atribuição.
- A Receita Federal e a RAIS não são usadas: os termos de uso não permitem a reprodução nem a transformação dos dados.
- **OpenStreetMap**: fábricas e áreas industriais. © colaboradores do OpenStreetMap, licença ODbL.
- **Wikidata**: organizações com coordenadas. Licença CC0.

Agradecemos às instituições e aos colaboradores que mantêm essas bases.

### Como instalar as fontes locais
Os dados não são versionados. Cada fonte tem um instalador que baixa para `data/`, confere o MD5 publicado pela fonte e registra a proveniência em `data/proveniencia.json`:

    python tools/fetch_fontes.py --listar            # fontes e registros existentes
    python tools/fetch_fontes.py osm-sudeste         # baixa o extrato Sudeste (Geofabrik)
    python tools/fetch_fontes.py osm-sudeste --registrar CAMINHO/sudeste-261220.osm.pbf --data 2026-12-20
                                                     # registra um arquivo baixado no navegador (confere MD5)
    python tools/fetch_fontes.py osm-sudeste --registrar CAMINHO/sudeste-261220.osm.pbf --data 2026-12-20 --md5 HASH
                                                     # idem, com o MD5 da mesma versão (use se o extrato atual
                                                     # for mais novo que o seu download; ver diretório bruto do Geofabrik)
    python tools/fetch_fontes.py --verificar         # confere presença e SHA-256 de cada registro
    python tools/fetch_fontes.py --teste             # testes offline do instalador

Depois de instalar, extraia os elementos industriais e de escritório de São Paulo:

    python tools/osm_industrial_sp.py data/osm/sudeste-AAAA-MM-DD.osm.pbf data/osm_industrial_sp.ndjson
    python tools/osm_industrial_sp.py --teste        # teste com fixture, sem dados reais

A caixa de São Paulo usada na extração é aproximada e inclui áreas de outros estados. Para o recorte oficial, filtre pelo polígono da UF (malha do IBGE em `data/br_ufs.geojson`):

    python tools/filtrar_uf.py data/osm_industrial_sp.ndjson data/osm_industrial_sp_uf.ndjson --uf 35
    python tools/filtrar_uf.py --listar-propriedades   # se a chave de código não for encontrada
    python tools/filtrar_uf.py --teste

A Receita Federal e a RAIS não estão no instalador, pelos motivos indicados acima.

### Banco local e dados para o globo
Os pontos filtrados por UF vão para um banco DuckDB local (`data/thot_geo.duckdb`, não versionado), que o globo consome por exportação:

    python tools/carregar_duckdb.py data/osm_industrial_sp_uf.ndjson       # carrega a tabela pontos_osm
    python tools/exportar_globo.py --chave landuse=industrial --limite 5000  # gera data/globo_pontos.json
    python tools/exportar_globo.py --busca metal --bbox -47,-24,-46,-23      # filtros por nome e caixa
    python tools/carregar_duckdb.py --teste
    python tools/exportar_globo.py --teste

O JSON exportado tem `lat`, `lng`, `label` e `kind` (`direct` para nó, `approx` para centroide de área), no mesmo formato de `data/sample_points.json`.
