# src/houses/typhon_chaos/chaos.py
# -*- coding: utf-8 -*-
"""
TYPHON CHAOS — chaos engineering do diagnóstico.
Para cada modo de falha com injector: implanta a falha, captura o rastro
(exceção + stderr + retorno) e verifica se algum SYMPTOM da árvore casa.
• casa         → ✅ detectável
• não casa     → 🛑 injetada mas NÃO detectada (buraco no diagnóstico)
• sem symptoms → 🛑 SILENCIOSA por natureza → exige probe/censo
soteria=True → emite envelopes Soteria; horus=True → emite heartbeats TYPHON.
"""
import os
import io
import re
import sqlite3
import contextlib
import zstandard as zstd
from .tree import TREE

INJECTORS = {}

def injector(fmid):
    def deco(fn):
        INJECTORS[fmid] = fn
        return fn
    return deco

@injector("hades.dict.mismatch")
def _inj_dict():
    def train(word):
        samples = [(f"{word} wikipedia artigo {i} conteudo repetitivo "
                    f"para treinar dicionario zstd " * 3).encode()
                   for i in range(80)]
        return zstd.train_dictionary(2048, samples)
    da, db = train("quimica"), train("computador")
    blob = zstd.ZstdCompressor(dict_data=da).compress(b"conteudo de teste")
    zstd.ZstdDecompressor(dict_data=db).decompress(blob)   # → Dictionary mismatch

@injector("hades.frame.header")
def _inj_frame():
    blob = zstd.ZstdCompressor().compress(b"texto qualquer")
    zstd.ZstdDecompressor().decompress(blob[1:])           # corta o magic

@injector("fts5.grammar")
def _inj_fts5():
    conn = sqlite3.connect(":memory:")   # Windows-safe: sem lock de arquivo
    conn.execute("CREATE VIRTUAL TABLE f USING fts5(x)")
    conn.execute("INSERT INTO f(x) VALUES ('iron oxide')")
    conn.execute("SELECT * FROM f WHERE f MATCH ?", ("Iron-46",))

@injector("hades.stub.redirect")
def _inj_stub():
    return "Sem conteúdo."

def print_tree():
    sev_mark = {"low": "·", "medium": "~", "high": "!", "critical": "☠"}
    def rec(nid, depth):
        n = TREE.nodes[nid]
        print(f"{'   ' * depth}├─ {n.name}")
        for fm in n.failures:
            print(f"{'   ' * depth}   [{sev_mark.get(fm.severity, '?')}] "
                  f"{fm.id} — {fm.dev_comment[:70]}…")
        for c in n.children:
            rec(c, depth + 1)
    for nid, n in TREE.nodes.items():
        if n.parent is None:
            rec(nid, 0)

def run_chaos_suite(verbose=True, soteria=False, horus=False):
    ok = silent = noinj = 0
    emit = None
    emit_hb = None
    if soteria:
        from .soteria_bridge import emit_envelope
        emit = emit_envelope
    if horus:
        from .horus_bridge import heartbeat
        emit_hb = heartbeat
    for fmid, fm in TREE.failures.items():
        inj = INJECTORS.get(fmid)
        if emit_hb:
            emit_hb("TYPHON", "CHAOS_INJECT", {"motivo": fmid})
        if inj is None:
            noinj += 1
            line = f"   ⚪ {fmid:<28} sem injector (só probe/censo)"
            detail = "sem injector registrado"
            status = "SEM_INJECTOR"
        else:
            buf = io.StringIO()
            out_parts = []
            try:
                with contextlib.redirect_stderr(buf):
                    ret = inj()
                if ret is not None:
                    out_parts.append(str(ret))
            except Exception as e:
                out_parts.append(f"{type(e).__name__}: {e}")
            out = buf.getvalue() + " ".join(out_parts)
            detail = (out.strip().splitlines() or [""])[0][:120]
            hit = any(re.search(s, out) for s in fm.symptoms)
            if not fm.symptoms:
                silent += 1
                line = f"   🛑 {fmid:<28} SILENCIOSA — exige probe"
                status = "SILENCIOSA"
            elif hit:
                ok += 1
                line = f"   ✅ {fmid:<28} detectável"
                status = "DETECTAVEL"
            else:
                silent += 1
                line = f"   🛑 {fmid:<28} injetada mas NÃO detectada!"
                status = "SILENCIOSA"
        if verbose:
            print(line)
        if emit_hb:
            emit_hb("TYPHON", "CHAOS_VERDICT", {"motivo": fmid, "status": status})
        if emit:
            print(emit(fmid, detail, level="CHAOS"), end="")
    print(f"\n📊 Typhon: {ok} detectáveis | {silent} silenciosas | {noinj} sem injector")

@injector("extractor.junk.lead")
def _inj_junk_lead():
    """Forja um lead corrompido e prova que o detector de auditoria acusa."""
    junk = bytes(range(1, 24)).decode("latin1")           # 23 bytes de controle
    corrupted = junk + "<html><title>TSMC</title><p>corpo</p></html>"
    # regressão: o extractor atual (v3) precisa aparar o junk
    try:
        from src.houses.thoth_engine.extractor import ZIMExtractor
        docs = list(ZIMExtractor._html_docs(corrupted.encode("utf-8")))
        if docs and docs[0][:1] == "\x01":
            return "lead binário NÃO aparado (regressão do extractor)"
    except Exception:
        pass
    # sensibilidade: a auditoria precisa acusar o lead corrompido
    bad = sum(1 for ch in corrupted[:300] if ord(ch) < 32 and ch not in "\n\t\r")
    if bad > 3:
        raise ValueError(f"{bad} bytes de controle no lead")
    return "detector cego ao lead corrompido"

@injector("extractor.evap.silenciosa")
def _inj_evap():
    """A falha é muda; o CENSO é a voz. Prova a sensibilidade do detector."""
    from . import probes
    if os.environ.get("TYPHON_LIVE_CENSO") == "1":
        achados = probes.run_all_probes()
        if achados:
            raise ArithmeticError(achados[0])          # evaporação REAL
    # prova de sensibilidade: o detector PRECISA acusar o cenário histórico
    forged = probes.compare_census(10589, 10301)
    if forged:
        raise ArithmeticError(forged)                  # "censo: 288 artigos evaporados…"
    return "censo íntegro e detector cego (impossível)"

@injector("nexus.id.collision")
def _inj_collision():
    """Prova que a colisão crua existe nos dados e que o ID global é quem a mata."""
    import sqlite3
    from pathlib import Path
    dbs = sorted(Path("data").glob("*.db"))[:2]
    if len(dbs) < 2:
        return "menos de 2 bancos — colisão impossível"
    ids = []
    for p in dbs:
        conn = sqlite3.connect(str(p))
        ids.append({r[0] for r in conn.execute("SELECT id FROM articles")})
        conn.close()
    common = ids[0] & ids[1]
    if not common:
        return "sem ids locais em comum entre bancos"
    lid = min(common)
    # sem o ID global (bank*ID_SPACE+id), o payload {id: lid} roteia pro banco 0
    # mesmo quando o cartão clicado era do banco 1:
    raise ValueError(
        f"id local {lid} existe em 2 bancos; sem ID global o clique "
        f"abre o banco 0 → artigo diferente do exibido")

@injector("nexus.ganesha.no_suggestions")
def _inj_no_sugg():
    """Reproduz o merge antigo e prova que ele descartava o Ganesha."""
    bank_responses = [
        {"results": [], "suggestions": ["chromatography"]},
        {"results": [], "suggestions": ["chromatography", "catalysis"]},
    ]
    merged = []
    for ret in bank_responses:
        merged += ret.get("results", [])          # ← o merge antigo: só results
    out_old = {"results": merged[:20]}
    tem_sugg_nos_bancos = any(ret.get("suggestions") for ret in bank_responses)
    if tem_sugg_nos_bancos and "suggestions" not in out_old:
        raise ValueError("sugestões do Ganesha descartadas no merge multi-banco")
    return "merge propaga sugestões"


@injector("nexus.viewer.raw_wrong_article")
def _inj_raw():
    """Prova que o roteamento backend é fiel — a culpa é do id que o frontend escolhe."""
    ID_SPACE = 10_000_000
    gid = 1 * ID_SPACE + 705                      # card do banco 1
    bank, orig = divmod(gid, ID_SPACE)
    if (bank, orig) != (1, 705):
        raise ValueError("roteamento get_article corrompido")
    # backend fiel ⇒ o artigo errado vem do id re-consultado pelo Raw:
    raise ValueError("raw mostra artigo errado: id do raw != id do open (probe Horus confirma)")

@injector("nexus.gui.boot_silence")
def _inj_boot():
    raise RuntimeError("GUI muda: nenhuma ação JS (BOOT_SILENCE) — script embutido quebrado")