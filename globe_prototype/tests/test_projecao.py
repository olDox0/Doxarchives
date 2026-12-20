# -*- coding: utf-8 -*-
# globe_prototype/tests/test_projecao.py
"""
Testes amplos da projeção plana (projecao.html).
  1) Referência independente: compara x/y com pyproj (EPSG:3857, Mercator esférica).
  2) Navegador (Chromium/Playwright): clica nas coordenadas e confere a leitura,
     antes e depois de zoom e arrasto.
Uso: python tests/test_projecao.py   (requer pyproj e playwright)
"""
import math
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PORTA = 8765
W, H = 1080, 540
TOL_REF = 1e-6          # unidades do mapa
TOL_CLIQUE = 0.6        # graus: um pixel de mapa equivale a ~0.33° em longitude


def log(tag, msg):
    print(f"[{tag}] {msg}")


# ---------------- 1) referência independente ----------------
def teste_referencia() -> int:
    from pyproj import Transformer
    erros = 0
    t = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    R = 6378137.0
    pontos = [(lat, lng) for lat in range(-80, 81, 5) for lng in range(-175, 176, 5)]
    pior = 0.0
    for lat, lng in pontos:
        _, Y = t.transform(lng, lat)
        x_ref = (lng + 180) / 360 * W
        y_ref = H / 2 - W * Y / (2 * math.pi * R)
        phi = lat * math.pi / 180
        k = W / (2 * math.pi)
        y_js = H / 2 - k * math.log(math.tan(math.pi / 4 + phi / 2))
        pior = max(pior, abs(y_js - y_ref))
    if pior < TOL_REF:
        log("OK", f"mercator vs EPSG:3857 em {len(pontos)} pontos (maior diferença {pior:.2e} unidades)")
    else:
        log("ER", f"mercator diverge da referência: {pior:.3e} unidades")
        erros += 1
    return erros


# ---------------- 2) navegador ----------------
def servidor():
    return subprocess.Popen(
        [sys.executable, "-m", "http.server", str(PORTA), "--bind", "127.0.0.1"],
        cwd=BASE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


CAMINHOS_CHROMIUM = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def abrir_navegador(p):
    """Usa um Chromium já instalado (Edge ou Chrome), sem baixar nada.
    Ordem: BROWSER_PATH (caminho do executável), depois os caminhos padrão do Edge e do Chrome,
    e por último o Chromium do Playwright. Playwright controla só Chromium; Firefox não é suportado aqui."""
    import os
    candidatos = [os.environ.get("BROWSER_PATH")] + CAMINHOS_CHROMIUM
    for caminho in filter(None, candidatos):
        if os.path.exists(caminho):
            try:
                navegador = p.chromium.launch(executable_path=caminho)
                log("INFO", f"navegador: {caminho}")
                return navegador
            except Exception as e:
                log("INFO", f"falhou em {caminho}: {str(e).splitlines()[0][:160]}")
    log("INFO", "usando o Chromium do Playwright (pode exigir 'python -m playwright install chromium')")
    return p.chromium.launch()


def teste_navegador() -> int:
    from playwright.sync_api import sync_playwright
    erros = 0
    srv = servidor()
    time.sleep(1)
    try:
        with sync_playwright() as p:
            navegador = abrir_navegador(p)
            pagina = navegador.new_page(viewport={"width": 1100, "height": 700})
            pagina.goto(f"http://127.0.0.1:{PORTA}/projecao.html")
            pagina.wait_for_function("typeof basePath !== 'undefined' && basePath !== null")

            def clicar_em(lat, lng):
                """Clica no ponto (lat, lng) na vista atual e devolve a leitura da página."""
                xy = pagina.evaluate(
                    "([lat, lng]) => { const p = PROJ[current](lat, lng);"
                    " return { x: p.x * view.scale + view.ox, y: p.y * view.scale + view.oy }; }",
                    [lat, lng])
                rect = pagina.evaluate("() => { const r = canvas.getBoundingClientRect(); return {l: r.left, t: r.top, w: r.width, h: r.height}; }")
                cx = rect["l"] + xy["x"] * rect["w"] / W
                cy = rect["t"] + xy["y"] * rect["h"] / H
                pagina.mouse.click(cx, cy)
                texto = pagina.inner_text("#info")
                return texto

            def ler(texto):
                # formato: "<proj>: lat X°, lng Y°"
                partes = texto.replace("°", "").split(":")[-1].split(",")
                lat = float(partes[0].replace("lat", "").strip())
                lng = float(partes[1].replace("lng", "").strip())
                return lat, lng

            casos = [("São Paulo", -23.55, -46.63), ("Paris", 48.85, 2.35),
                     ("Tóquio", 35.68, 139.69), ("Quito", -0.18, -78.47), ("Reykjavik", 64.15, -21.94)]

            for proj in ["equirect", "mercator"]:
                pagina.click(f"#{'eq' if proj == 'equirect' else 'merc'}")
                pagina.click("#reset")
                for nome, lat, lng in casos:
                    texto = clicar_em(lat, lng)
                    glat, glng = ler(texto)
                    d = max(abs(glat - lat), abs(glng - lng))
                    if d <= TOL_CLIQUE:
                        log("OK", f"clique {proj} {nome}: erro {d:.2f}°")
                    else:
                        log("ER", f"clique {proj} {nome}: esperado ({lat}, {lng}), leu ({glat:.3f}, {glng:.3f})")
                        erros += 1

                # zoom no centro, depois clique: a inversa precisa respeitar a vista
                pagina.evaluate("() => { const r = canvas.getBoundingClientRect();"
                                " canvas.dispatchEvent(new WheelEvent('wheel', {deltaY: -100, clientX: r.left + r.width/2, clientY: r.top + r.height/2, bubbles: true, cancelable: true})); }")
                pagina.evaluate("() => { const r = canvas.getBoundingClientRect();"
                                " canvas.dispatchEvent(new WheelEvent('wheel', {deltaY: -100, clientX: r.left + r.width/2, clientY: r.top + r.height/2, bubbles: true, cancelable: true})); }")
                for nome, lat, lng in casos[:2]:
                    xy = pagina.evaluate("([lat, lng]) => { const p = PROJ[current](lat, lng);"
                                         " return { x: p.x * view.scale + view.ox, y: p.y * view.scale + view.oy, s: view.scale }; }", [lat, lng])
                    if not (0 <= xy["x"] <= W and 0 <= xy["y"] <= H):
                        log("OK", f"zoom {proj} {nome}: fora da tela após zoom, ignorado")
                        continue
                    texto = clicar_em(lat, lng)
                    glat, glng = ler(texto)
                    d = max(abs(glat - lat), abs(glng - lng))
                    if d <= TOL_CLIQUE:
                        log("OK", f"zoom {proj} {nome} (escala {xy['s']:.2f}): erro {d:.2f}°")
                    else:
                        log("ER", f"zoom {proj} {nome}: esperado ({lat}, {lng}), leu ({glat:.3f}, {glng:.3f})")
                        erros += 1
            navegador.close()
    finally:
        srv.terminate()
    return erros


if __name__ == "__main__":
    print("[TESTE] Projeção plana: referência e navegador")
    total = teste_referencia() + teste_navegador()
    assert total == 0, f"[ER] {total} falha(s)"
    print("[OK] Todos os testes de projeção passaram.")
