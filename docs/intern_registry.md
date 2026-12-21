# Registro de problemas internos (ProDeNov 7.5)

Formato: `YYYY.MM.DD - CONTEXTO - DESCRIÇÃO - evidências`

2026.12.21 - cruzamento geográfico (src/houses/geo_cruzamento) - DECISÃO: fonte CEMPRE/IBGE aprovada para protótipo interno. Receita Federal excluída: termos de uso proíbem reprodução e transformação sem autorização prévia. Dados agregados apenas, sem registros individuais. Evidências: docs/superpowers/specs/2026-12-21-cruzamento-geografico-cli-design.md; termo BC250 e termos da Receita lidos em 2026-12-20/21. Status: aberta, sem testes executados.

---

2026.12.19 - globe_prototype - DÍVIDA TÉCNICA: desempenho do globo com muitos pontos e instabilidade de medição.
Descrição: com pointsMerge desligado, cada ponto é um objeto 3D separado (uma chamada de desenho por ponto). Com 10 mil pontos, o FPS cai para cerca de 13. Com merge ligado, sobe para 46 a 58 FPS. Hover (teste de ponteiro) sobre pontos mostrou comportamento contraditório em 10 mil pontos, sem explicação ainda. Fronteiras pesam de 5 a 10 FPS em 5 mil pontos, mas não são o gargalo principal. Os resultados variaram entre sessões no mesmo PC (10 mil pontos com fronteiras: 58 FPS; sem fronteiras: 13 FPS), o que indica ambiente instável (aba de vídeo ativa, possível renderização por software, economia de energia).
Evidências: saídas `[PROBE]` e `console.table` das medições `?bench=1&probe=5000`, `?bench=1&probe=10000`, `?bench=1&probe=1000` e `?probe=5000&nocountries=1`, colados na conversa de 19/12/2026. Commits: `dfb5a52`, `cdb160d`, `f74ae1b`, `4f6c516`.
Pendências: confirmar o renderizador WebGL em `about:support`; repetir A/B na mesma sessão, com ambiente controlado; medir o recorte do hemisfério no modo normal, com dados reais; investigar o caso do hover em 10 mil pontos; avaliar agregação por zoom e textura para o mapa.
Status: aberta.

---

2026.12.19 - globe_prototype - DÍVIDA TÉCNICA: reprodução do world-atlas bloqueada.
Descrição: o script `prepublish` do world-atlas baixa dados de naciscdn.org (Natural Earth), bloqueado nesta sessão. O `countries-110m.geo.json` usa o artefato do npm, sem reprodução a partir do código-fonte.
Evidências: `thirdparty.toml` (`reproduced = false`); erro 403 do proxy ao acessar naciscdn.org.
Pendências: gerar o JSON em outra máquina ou liberar o domínio, e comparar o SHA-256.
Status: aberta.

---

2026.12.19 - globe_prototype - DÍVIDA TÉCNICA: quebra de linha no Windows alterava arquivos de terceiros.
Descrição: `core.autocrlf=true` converteu LF para CRLF em `libs/globe.gl.min.js` no checkout do Windows (+35 bytes), quebrando o hash do manifesto.
Evidências: `certutil` mostrou hash diferente; `git ls-files --eol` mostrou `w/lf` após a correção.
Status: resolvida com `.gitattributes` (commit `39399f6`). Manter o registro para referência.

---

2026.12.20 - globe_prototype/projecao.html - RESOLVIDO: linhas horizontais atravessando o mapa plano.
Descrição: polígonos que cruzam o antimeridiano (Rússia, Fiji, Antártida) eram desenhados ligando +180° a -180°, gerando linhas retas. Corrigido com desenrolamento das longitudes de cada anel (`unwrapRing`), com auto-teste no console.
Evidências: captura de tela antes e depois, validada pelo usuário no Amaranth; console com `[OK]` nos cinco testes.
Pendência aberta: a Mercator limita a latitude a ±85°, então a Antártida fica cortada nessa projeção. Decisão de design, não bug.
Desempenho: mapa plano fluido no Amaranth (zoom e arrasto), com caminhos pré-calculados por projeção (`Path2D`).
Status: resolvida.

---

2026.12.20 - globe_prototype - MEDIÇÃO: desempenho do globo em duas máquinas (bench `?bench=1&probe=N`, mediana de 3 repetições).
Descrição: sem `pointsMerge`, o desempenho cai para 14 a 26 FPS em 5 mil e 10 mil pontos, nas duas máquinas. Com merge, o globo fica próximo de 60 FPS no bluebaby até 10 mil pontos. No notebook anterior (Thoth), com merge, 5 mil pontos davam cerca de 18 FPS e 10 mil, cerca de 46 a 58 FPS. Hover não mostrou custo consistente: no bluebaby, com merge, a versão com hover foi igual ou melhor, e no notebook os resultados se contradisseram. Mantido hover desligado por padrão até medir no Amaranth.
Evidências: tabelas `console.table` das medições `?bench=1&probe=5000` e `?bench=1&probe=10000` nos dois computadores, em 19 e 20/12/2026.
Pendências: medir o mesmo bench no Amaranth (ambiente limitado, referência de produção); decidir o limite de pontos por ambiente; revisar o caso do hover.
Status: aberta, com foco em coordenadas. Desempenho fica em espera porque o mapa plano já está fluido no Amaranth.
