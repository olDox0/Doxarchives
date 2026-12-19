# src/houses/benzaiten_gui/thoth_window.py
"""
ThothWindow — Camada 4: o laço que fecha o circuito (agora MULTI-BANCO).
=========================================================================
• search      : busca em TODOS os data/*.db, mesclada por rank; cada
                resultado carrega {db, cat} para roteamento e categorias.
• get_article : roteia pelo payload["db"] (default: banco primário).
• article     : NOVO — JSON estruturado (text/sections/keywords) p/ API.
• stats       : stats do primário + total_articles/total_raw_mb/dbs[].
• suggest     : títulos vivos amostrados de todos os bancos.
Regra de Ma'at: sem banco no disco, make_handlers cai em modo demo e a
janela abre do mesmo jeito.
"""
import logging
import sys
import re
import threading
import sqlite3
from collections import Counter
from pathlib import Path


from .frontend_assembler import FrontendAssembler
from .handlers import make_handlers
from .core import BenzaitenWindow, DXGUI_ORIGIN
from .hermes_router import HermesRouter
from src.houses.thoth_engine.federated import FederatedEngine, HadesSource
from src.houses.thoth_engine.federated.gui_bridge import ID_SPACE, serialize_gui_results


_log = logging.getLogger("thoth.gui")
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DATA_DIR = _PROJECT_ROOT / "data"
_DEFAULT_DB = _DATA_DIR / "thoth_zstd_v8.db"

_CAT_LABEL = (
    ("chem", "Química"),
    ("computer", "Computação"),
    ("zstd_v8", "Computação"),
    ("math", "Matemática"),
    ("wiktionary", "Dicionário"),
)

_STOPS = {
    "this", "that", "with", "from", "have", "has", "had", "were", "was",
    "are", "is", "the", "and", "for", "not", "but", "its", "it", "as",
    "um", "uma", "para", "com", "como", "mais", "pelo", "pela", "seus",
    "suas", "entre", "sobre", "depois", "através", "também", "sendo",
    "wikipédia", "wikipedia", "artigo", "artigos",
}

def _label(stem: str) -> str:
    for key, lab in _CAT_LABEL:
        if key in stem:
            return lab
    return "Acervo"


class ThothWindow:
    def __init__(self, db_path=None, dict_path=None,
                 title="Thotharchive", width=1280, height=820):
        self.db_path = str(db_path) if db_path else str(_DEFAULT_DB)
        self.dict_path = dict_path
        self.win = BenzaitenWindow(title, width, height, mode="web")
        self.router = HermesRouter(self.win)

        try:
            self._html = FrontendAssembler().compose()
        except FileNotFoundError as e:
            raise RuntimeError("Frontend do Thotharchive incompleto.\ncausa: " + str(e)) from e

        # --- descobre todos os bancos do acervo (primário primeiro) ---
        self._db_list = self._discover_dbs()
        self._sets = [(stem, make_handlers(str(p), dict_path))
                      for stem, p in self._db_list]

        # Source IDs are unique even if two paths share the same filename stem.
        federated_sources = []
        self._federated_source_map = {}
        for bank, (stem, db_path) in enumerate(self._db_list):
            source_id = f"gui:{bank}:{stem}"
            source_dict = self._resolve_dict_path(db_path, dict_path)
            federated_sources.append(
                HadesSource(source_id, db_path, dict_path=source_dict)
            )
            self._federated_source_map[source_id] = (bank, stem)
        self._federated_engine = FederatedEngine(federated_sources)

        self._js_stages = []
        self._boot_actions = 0
        self._handlers = {
            "search": self._h_search,
            "get_article": self._h_get_article,
            "get_article_raw": self._h_get_article_raw,  # NOVO
            "article": self._h_article,
            "stats": self._h_stats,
            "suggest": self._h_suggest,
            "client_error": self._h_client_error,
            "js_stage": self._h_js_stage,
        }

        for action, fn in self._handlers.items():
            self.router.register_action(action, self._counted(fn))
        _log.info("[THOTH.GUI] %d ação(ões): %s | bancos: %s",
                  len(self._handlers), ", ".join(sorted(self._handlers)),
                  ", ".join(s for s, _ in self._db_list))

        @self.win.on_ready
        def _pronto():
            self.win.load_html(self._html)

    # ------------------------------------------------------------------ #
    def _discover_dbs(self):
        primary = Path(self.db_path)
        dbs = [(primary.stem, primary)]
        if _DATA_DIR.exists():
            for p in sorted(_DATA_DIR.glob("*.db")):
                if p.resolve() != primary.resolve() and p.stat().st_size > 0:
                    dbs.append((p.stem, p))
        return dbs

    # ------------------------------------------------------------------ #
    @staticmethod
    def _resolve_dict_path(db_path, explicit_dict_path=None):
        """Resolve the same per-database dictionary NexusSearcher would auto-select."""
        if explicit_dict_path:
            return str(explicit_dict_path)
        parent = Path(db_path).parent
        candidates = sorted(parent.glob("*.zdict"))
        if not candidates:
            candidates = sorted((parent / "dicts").glob("*.zdict"))
        return str(candidates[0]) if candidates else ""

    def _h_search(self, payload):
        payload = payload or {}
        query = (payload.get("query") or "").strip()
        limit = int(payload.get("limit", 20))
        selected_map = self._federated_source_map
        engine = self._federated_engine
        requested_db = payload.get("db")

        if requested_db:
            selected_map = {
                source_id: route
                for source_id, route in self._federated_source_map.items()
                if route[1] == requested_db
            }
            if not selected_map:
                return {"results": [], "notice": f"Banco não encontrado: {requested_db}"}
            selected_sources = [
                source for source in self._federated_engine.sources
                if source.source_id in selected_map
            ]
            engine = FederatedEngine(selected_sources)

        try:
            response = engine.search(query, limit=limit)
            merged = serialize_gui_results(
                response,
                selected_map,
                encode_id=self._encode_id,
                label_for_source=_label,
            )
        except Exception as exc:
            _log.exception("[THOTH.GUI] busca federada falhou")
            return {"results": [], "notice": f"Falha na busca federada: {exc}"}

        notices = []
        for failure in response.failures:
            route = selected_map.get(failure.source_id)
            source_name = route[1] if route else failure.source_id
            notices.append(f"{source_name}: {failure.error}")
        out = {"results": merged}

        # Preserve the legacy demo mode only when every configured Hades source
        # failed to open. Never mix demo records into valid corpus results.
        if (
            not merged
            and response.failures
            and len(response.failures) == len(selected_map)
        ):
            for bank, (stem, hset) in enumerate(self._sets):
                if requested_db and stem != requested_db:
                    continue
                try:
                    fallback = hset["search"]({"query": query, "limit": limit}) or {}
                    for item in fallback.get("results", []):
                        item = dict(item)
                        record_id = int(item["id"])
                        if not 0 <= record_id < ID_SPACE:
                            continue
                        item["ref"] = record_id
                        item["id"] = self._encode_id(bank, record_id)
                        item["db"] = stem
                        item["cat"] = _label(stem)
                        merged.append(item)
                except Exception as exc:
                    _log.warning("[THOTH.GUI] fallback demo em %s falhou: %s", stem, exc)
            out["results"] = merged[:limit]

        # Keep the existing suggestion behavior, but only on a true zero-hit query.
        if not merged and query:
            suggestions = []
            for bank, (stem, hset) in enumerate(self._sets):
                if requested_db and stem != requested_db:
                    continue
                try:
                    fallback = hset["search"]({"query": query, "limit": limit}) or {}
                    suggestions.extend(fallback.get("suggestions", []))
                except Exception as exc:
                    _log.warning("[THOTH.GUI] sugestões em %s falharam: %s", stem, exc)
            seen, deduped = set(), []
            for item in suggestions:
                key = str(item).casefold()
                if key not in seen:
                    seen.add(key)
                    deduped.append(item)
            if deduped:
                out["suggestions"] = deduped[:5]

        if notices:
            out["notice"] = (
                f"{len(notices)} fonte(s) com falha: " + " | ".join(notices)
            )
        try:
            from src.houses.typhon_chaos.horus_bridge import heartbeat
            heartbeat("TYPHON", "SEARCH",
                      {"query": query, "results": len(merged),
                       "suggestions": len(out.get("suggestions", [])),
                       "source_failures": len(notices)})
        except Exception:
            pass
        return out

    def _h_get_article(self, payload):
        payload = dict(payload or {})
        bank, orig = self._decode_id(payload.get("id", 0))
        if not 0 <= bank < len(self._sets):
            return {
                "id": payload.get("id", 0),
                "title": "Identificador de banco inválido",
                "path": "",
                "raw_size": 0,
                "html": "<p>Identificador de banco inválido.</p>",
            }
        payload["id"] = orig
        try:
            from src.houses.typhon_chaos.horus_bridge import heartbeat
            heartbeat("TYPHON", "GET_ARTICLE",
                      {"id_recebido": payload.get("id"), "bank": bank,
                       "orig": orig, "raw": bool(payload.get("raw"))})
        except Exception:
            pass
        stem, hset = self._sets[bank]
        res = hset["get_article"](payload)
        if isinstance(res, dict):
            res["ref"] = orig
            res["id"] = self._encode_id(bank, orig)
            res["db"] = stem
            res["source"] = self._source_label(stem)
            res["category"] = _label(stem)
            if (res.get("raw_size") or 0) == 0:          # stub/redirect sem corpo
                res["empty"] = True
                res["related"] = self._related(bank, orig, res.get("title") or "")
        return res

    def _related(self, bank, orig, title):
        """Alvos prováveis para stubs/redirects: FTS no próprio banco."""
        try:
            from .handlers import _fts_safe
            stem, p = self._db_list[bank]
            conn = sqlite3.connect(str(p))
            rows = conn.execute(
                "SELECT a.id, a.title FROM articles_fts f "
                "JOIN articles a ON a.id = f.rowid "
                "WHERE articles_fts MATCH ? AND a.id != ? "
                "ORDER BY f.rank LIMIT 4",
                (_fts_safe(title), orig)).fetchall()
            conn.close()
            return [{"id": self._encode_id(bank, r[0]), "title": r[1]} for r in rows]
        except Exception:
            return []

    def _source_label(self, stem: str) -> str:
        zdir = _DATA_DIR / "zim"
        key = ("chemistry" if "chem" in stem
               else "computer" if ("computer" in stem or "zstd_v8" in stem)
               else stem)
        if zdir.exists():
            for z in sorted(zdir.glob("*.zim")):
                if key in z.name.lower():
                    m = re.search(r"(\d{4}-\d{2})", z.name)
                    return f"ZIM {m.group(1) if m else '?'}"
        return _label(stem)

    # API-ready: JSON estruturado, independente da formatação do leitor. #
    def _h_article(self, payload):
        payload = dict(payload or {})
        bank, orig = self._decode_id(payload.get("id", 0))
        named = payload.get("db")
        if named:
            matches = [i for i, (stem, _) in enumerate(self._db_list) if stem == named]
            if not matches:
                return {"error": f"banco não encontrado: {named}"}
            bank = matches[0]
        if not 0 <= bank < len(self._sets):
            return {"error": "identificador de banco inválido"}

        stem, p = self._db_list[bank]
        hset = self._sets[bank][1]
        conn = None
        try:
            conn = sqlite3.connect(str(p))
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT id, title, path, raw_size, compressed_content "
                "FROM articles WHERE id = ?", (orig,)).fetchone()
        except Exception as e:
            return {"error": str(e)}
        finally:
            if conn is not None:
                conn.close()

        if not row:
            return {"error": "artigo não encontrado"}
        try:
            text = hset["_decompress"](row["compressed_content"])
        except Exception as e:
            _log.exception("[THOTH.GUI] falha ao descomprimir %s/%s", stem, orig)
            return {"error": f"falha na descompressão do artigo {orig} em {stem}: {e}"}

        return {
            "id": self._encode_id(bank, row["id"]),
            "ref": row["id"],
            "title": row["title"],
            "path": row["path"],
            "db": stem,
            "category": _label(stem),
            "raw_size": row["raw_size"],
            "text": text,
            "sections": self._sections(text),
            "keywords": self._keywords(text),
        }
        
    def _h_stats(self, payload):
        base = self._sets[0][1]["stats"](payload) or {}
        total_a, total_raw, dbs = 0, 0, []
        for stem, p in self._db_list:
            try:
                conn = sqlite3.connect(str(p))
                n, s = conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(raw_size),0) FROM articles"
                ).fetchone()
                conn.close()
            except Exception:
                n, s = 0, 0
            total_a += n
            total_raw += s
            dbs.append({"stem": stem, "label": _label(stem), "articles": n})
        base["total_articles"] = total_a
        base["total_raw_mb"] = round(total_raw / 1024 / 1024, 1)
        base["dbs"] = dbs
        return base

    def _h_suggest(self, payload):
        n = int((payload or {}).get("n", 8))
        per = max(2, n // max(1, len(self._db_list)))
        titles = []
        for stem, p in self._db_list:
            try:
                conn = sqlite3.connect(str(p))
                rows = conn.execute(
                    "SELECT title FROM articles WHERE title IS NOT NULL "
                    "AND length(title) BETWEEN 6 AND 28 "
                    "ORDER BY RANDOM() LIMIT ?", (per,)).fetchall()
                conn.close()
                titles += [r[0] for r in rows if r[0]]
            except Exception:
                continue
        import random
        random.shuffle(titles)
        return {"suggestions": titles[:n]}

    @staticmethod
    def _sections(text):
        """Heurística API: linhas curtas sem pontuação final = headings."""
        sections, heading, buf = [], None, []
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            is_head = (len(line) <= 64
                       and not line.endswith((".", ",", ";", ":"))
                       and line[:1].isupper())
            if is_head and buf:
                sections.append({"heading": heading or "", "text": " ".join(buf)})
                heading, buf = line, []
            elif is_head and not buf:
                heading = heading or line
            else:
                buf.append(line)
        if buf:
            sections.append({"heading": heading or "", "text": " ".join(buf)})
        return sections

    @staticmethod
    def _keywords(text, top=8):
        words = re.findall(r"[A-Za-zÀ-ÿ]{4,}", text)
        cnt = Counter(w.lower() for w in words if w.lower() not in _STOPS)
        return [w for w, _ in cnt.most_common(top)]

    def run(self):
        self.win.run()
        
    def _encode_id(self, bank: int, orig) -> int:
        return bank * ID_SPACE + int(orig)

    def _decode_id(self, gid):
        gid = int(gid or 0)
        return gid // ID_SPACE, gid % ID_SPACE
        
    def _counted(self, fn):
        def wrapped(payload):
            self._boot_actions += 1
            return fn(payload)
        return wrapped

    def _h_js_stage(self, payload):
        self._js_stages.append(payload or {})
        _log.info("[GUI/JS] %s → %s", (payload or {}).get("file"), (payload or {}).get("phase"))
        return {"ok": True}

    def _h_client_error(self, payload):
        p = payload or {}
        _log.error("🔥 [GUI/JS] %s (linha %s, col %s)", p.get("msg"), p.get("line"), p.get("col"))
        try:
            from src.houses.typhon_chaos.horus_bridge import heartbeat
            heartbeat("TYPHON", "CLIENT_ERROR",
                      {"msg": str(p.get("msg")), "line": p.get("line")})
        except Exception:
            pass
        return {"ok": True}

    def _boot_watchdog(self):
        if self._boot_actions > 0:
            return
        started = [s.get("file") for s in self._js_stages if s.get("phase") == "start"]
        oked = {s.get("file") for s in self._js_stages if s.get("phase") == "ok"}
        broken = [f for f in started if f not in oked]
        msg = (f"🛑 [TYPHON/BOOT] GUI muda: nenhuma ação JS em 8s. "
               f"iniciados={started or 'nenhum'} quebrados={broken or 'ver client_error no log'} "
               f"→ abra frontend/_preview.html no browser para ver o erro.")
        print(msg, file=sys.stderr)
        _log.error("%s", msg)
        try:
            from src.houses.typhon_chaos.horus_bridge import heartbeat
            heartbeat("TYPHON", "BOOT_SILENCE", {"started": started, "broken": broken})
        except Exception:
            pass
            
    def _h_get_article_raw(self, payload):
        """Retorna o artigo completo descomprimido (modo raw para auditoria)."""
        payload = dict(payload or {})
        bank, orig = self._decode_id(payload.get("id", 0))
        db_name = payload.get("db")

        if db_name:
            matches = [i for i, (stem, _) in enumerate(self._db_list) if stem == db_name]
            if not matches:
                return {"notice": f"Banco não encontrado: {db_name}", "content": "", "raw_size": 0}
            bank = matches[0]

        if not 0 <= bank < len(self._sets):
            return {"notice": "Identificador de banco inválido", "content": "", "raw_size": 0}

        stem, db_path = self._db_list[bank]
        hset = self._sets[bank][1]
        conn = None
        try:
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT title, compressed_content, raw_size FROM articles WHERE id = ?",
                (orig,)
            ).fetchone()
        except Exception as e:
            _log.exception("[RAW] falha ao consultar %s/%s", stem, orig)
            return {"notice": f"Falha ao consultar {stem}: {e}", "content": "", "raw_size": 0}
        finally:
            if conn is not None:
                conn.close()

        if not row:
            return {"notice": "Artigo não encontrado", "content": "", "raw_size": 0}

        try:
            content = hset["_decompress"](row["compressed_content"])
        except Exception as e:
            _log.exception("[RAW] falha ao descomprimir %s/%s", stem, orig)
            return {"notice": f"Falha na descompressão em {stem}: {e}", "content": "", "raw_size": row["raw_size"]}

        return {
            "title": row["title"],
            "content": content,
            "raw_size": row["raw_size"],
            "mode": "raw",
            "chars": len(content),
            "id": self._encode_id(bank, orig),
            "db": stem,
        }

