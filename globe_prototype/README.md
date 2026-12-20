# Protótipo do globo (globe.gl)

Protótipo isolado para testar visualização de pontos em globo, com estética CRT e baixo custo.

## Conteúdo
- `libs/globe.gl.min.js`: globe.gl 2.33.0 (MIT), autocontido (inclui three.js). Licença em `libs/globe.gl.LICENSE`.
- `index.html`: página de teste. Carrega `data/sample_points.json` e aplica o objeto `CONFIG`.
- `data/sample_points.json`: 3 pontos de exemplo. `kind` marca coordenada direta ou aproximada.

## Como testar
    cd globe_prototype
    python -m http.server 8000
Abra http://localhost:8000

## Calibração (pontos de partida)
- `pointRadius`, `pointAltitude`: legibilidade dos pontos.
- `autoRotateSpeed`: 0 para desligar.
- `pixelRatioCap`: 1 para priorizar desempenho.
- Escala de pontos: testar com 1k, 5k e 20k pontos e medir FPS no navegador.

## Pendências para a integração
- Ligação com o backend (endpoint por bbox ou JSON por região).
- Origem da coordenada: P625 direta, ou aproximada por P17/P131 (campo `kind`).
- Fonte pixel local para o tema CRT (ainda não incluída).
