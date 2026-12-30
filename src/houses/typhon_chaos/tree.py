# src/houses/typhon_chaos/tree.py
# -*- coding: utf-8 -*-
"""
TYPHON CHAOS — árvore de diagnóstico (conhecimento declarativo).
Sistemas → modos de falha → sintomas + comentário do dev + mitigação.
Semente: as falhas REAIS desta forja. Soteria emite, Horus observa,
Typhon SABE — e o chaos prova que ele sabe.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional

@dataclass
class FailureMode:
    id: str
    name: str
    severity: str = "high"          # low | medium | high | critical
    symptoms: tuple = ()            # regex p/ logs (Soteria/Horus/stderr)
    dev_comment: str = ""           # o facilitador humano
    mitigation: str = ""

@dataclass
class Node:
    id: str
    name: str
    parent: Optional[str] = None
    children: List[str] = field(default_factory=list)
    failures: List[FailureMode] = field(default_factory=list)

class DiagnosticTree:
    def __init__(self):
        self.nodes: Dict[str, Node] = {}
        self.failures: Dict[str, FailureMode] = {}

    def node(self, nid, name, parent=None):
        n = Node(nid, name, parent)
        self.nodes[nid] = n
        if parent in self.nodes:
            self.nodes[parent].children.append(nid)
        return n

    def failure(self, nid, **kw):
        fm = FailureMode(**kw)
        self.nodes[nid].failures.append(fm)
        self.failures[fm.id] = fm
        return fm

TREE = DiagnosticTree()

TREE.node("thoth", "Thotharchive (raiz)")
TREE.node("hades", "Hades · Zstd + FTS5", "thoth")
TREE.node("extractor", "Extractor · coleta ZIM", "hades")
TREE.node("nexus", "Nexus/Benzaiten · GUI multi-banco", "thoth")

# ── semente de conhecimento (falhas já vividas) ───────────────────────
TREE.failure("hades", id="hades.dict.mismatch", name="Dictionary mismatch",
    severity="critical", symptoms=(r"Dictionary mismatch",),
    dev_comment="Indexador e buscador têm de carregar o MESMO .zdict. "
                "Compare dictID do frame vs dictID do arquivo "
                "(diagnose_dict_id.py). INSERT OR IGNORE mantém blobs "
                "antigos: reindexar exige banco novo.",
    mitigation="banco novo + reindex com o dict atual; fallback plain no searcher.")

TREE.failure("hades", id="hades.frame.header", name="Frame header corrompido",
    severity="critical", symptoms=(r"content size from frame header",),
    dev_comment="O pattern_codec cortava o 1º byte achando que era flag; "
                "o magic do Zstd é \\x28\\xb5\\x2f\\xfd — nunca 0x00/0x01.",
    mitigation="detectar o magic antes de fatiar (pattern_codec v2).")

TREE.failure("extractor", id="extractor.junk.lead", name="Lead binário no artigo",
    severity="high", symptoms=(r"bytes de controle no lead",),
    dev_comment="Cluster ZIM = tabela de offsets + blobs concatenados. Scan "
                "cego cola o lixo no 1º 'artigo'. Extrair blob a blob.",
    mitigation="extractor v3 (clusterPtrPos + tabela de offsets).")

TREE.failure("extractor", id="extractor.evap.silenciosa",
    name="Evaporação silenciosa de artigos", severity="critical",
    symptoms=(r"artigos evaporados",),          # ← a voz do censo (antes: mudo)
    dev_comment="Frames na fronteira do chunk de 8MB e clusters >15MB morriam "
                "em except:pass SEM sintoma — o pipeline é mudo. A única lente "
                "é o CENSO de três vias (ZIM → correia → Hades); o regex acima "
                "é exatamente o que o probe emite. Falha silenciosa só morre com probe.",
    mitigation="probes.census_pair sob --probe / TYPHON_LIVE_CENSO=1; "
               "injector prova sensibilidade com censo forjado.")

TREE.failure("hades", id="fts5.grammar", name="Gramática do FTS5",
    severity="high", symptoms=(r"fts5: syntax error", r"no such column: \d+"),
    dev_comment="FTS5 não é texto livre: '.', '-', ':' e parênteses viram "
                "operadores. Sugestões vivas servem títulos com esses chars.",
    mitigation="_fts_safe (aspas por palavra) no handlers e no NexusSearcher.")

TREE.failure("nexus", id="nexus.id.collision", name="Colisão de IDs multi-banco",
    severity="high", symptoms=(r"artigo diferente do exibido",),
    dev_comment="Dois bancos, mesmos ids locais; o clique roteava pro banco 0. "
                "ID global = bank*ID_SPACE + id; decode no get_article.",
    mitigation="ID_SPACE=10M em thoth_window.")

TREE.failure("hades", id="hades.stub.redirect",
    name="Stub/redirecionamento 'Sem conteúdo'", severity="low",
    symptoms=(r"Sem conteúdo",),
    dev_comment="Artigos de ~0.1KB (ex: 'Methylprednisolone esters') são "
                "stubs/soft-redirects do próprio ZIM. Não é corrupção: é a "
                "fonte. A UI deve rotular como stub, não como erro.",
    mitigation="get_article rotula stub quando corpo vazio e raw_size<300.")
    
TREE.failure("nexus", id="nexus.ganesha.no_suggestions",
    name="Você-quis-dizer mudo em query errada", severity="medium",
    symptoms=(r"sugest..es do Ganesha descartadas",),
    dev_comment="O merge multi-banco do _h_search só propagava 'results'; "
                "quando os dois bancos voltavam vazios, as 'suggestions' do "
                "Ganesha morriam no caminho e o frontend recebia [].",
    mitigation="_h_search agrega e dedupa suggestions quando merged está vazio.")

TREE.failure("nexus", id="nexus.viewer.raw_wrong_article",
    name="Raw exibe o primeiro artigo, não o aberto", severity="high",
    symptoms=(r"raw mostra artigo errado", r"id do raw .id do open"),
    dev_comment="O handler do toggle Raw no ui.js não reusa o id global "
                "armazenado no open — re-consulta com id do primeiro card. "
                "Probe: heartbeats TYPHON/GET_ARTICLE no Horus mostram o id "
                "recebido a cada clique; open vs raw devem coincidir.",
    mitigation="ui.js: Raw usa state.currentId (o id do open), nunca results[0].")

TREE.failure("nexus", id="nexus.gui.boot_silence",
    name="GUI muda: boot JS morreu em silêncio", severity="high",
    symptoms=(r"GUI muda|BOOT_SILENCE|client_error",),
    dev_comment="Webview abriu mas nenhuma ação chegou ao Hermes: um syntax "
                "error num script embutido mata o bundle inteiro. O GUARD do "
                "assembler reporta via client_error/js_stage; o watchdog de 8s "
                "grita no terminal + thoth_errors.log + Horus.",
    mitigation="frontend_assembler com guard onerror + estágios por script; "
               "thoth_window com watchdog de boot.")