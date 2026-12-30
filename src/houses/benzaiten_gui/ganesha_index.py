# src/houses/benzaiten_gui/ganesha_index.py
# -*- coding: utf-8 -*-
"""
🐘 Ganesha — "você quis dizer" para o corpus denso do Thoth (9.6k títulos).
Módulo próprio (Atena/OSL): responsabilidade única, testável isolado.

O BUG QUE ESTE CÓDIGO MATA (forense, p/ o próximo não reincidir):
  1) head_cov contava bloco matching de 1 letra no início da query → o 'l'
     solitário de 'Glowmatography' (g'l'ow…) dava hc 0.10 > 0 e DESLIGAVA a
     penalidade de sufixo. Corrigido: head só conta com >= MIN_HEAD (3) letras.
  2) SequenceMatcher.ratio é cego a ONDE o bloco mora → o sufixo '-ography'
     (7 letras em ordem) dava seq 0.75 e, com peso 0.45, passava o sufixo-ruído
     no cutoff. Corrigido: o score só é considerado se o candidato passar num
     GATE DE PLAUSIBILIDADE (4 cláusulas; basta 1). O sufixo-ruído falha nas 4:
       seq>=SEQ_EXACT          quase-idêntico (1 typo no corpo)
       head>=MIN_HEAD          começa igual à query (radical ancorado)
       qn[:PREF_SUB] in cn     embute o começo da query como pedaço contíguo
       max_block>=len(qn)-SUB  contém a query quase inteira (palavra na 2ª pos)
     Sufixo-puro não é quase-idêntico, não ancora, não embute o começo e o maior
     bloco dele ('ography'=7) é < len-2 → rejeitado ANTES de pontuar.

Ma'at / escala: 1 SequenceMatcher por par, só nos ≤400 pré-filtrados (~3 ms).
NUNCA no corpus. Stdlib + sqlite3 só. Build no boot (thread, não-fatal).
"""
import math
import sqlite3
import threading
import time
import unicodedata
from difflib import SequenceMatcher


class SuggestionIndex:
    __slots__ = ("_db_path", "_titles", "_norm_titles",
                 "_tri", "_idf", "_pref", "_built", "_lock", "_warm")

    # pesos do score (só ranqueia os já plausíveis) — tune aqui.
    W_SEQ, W_CNT, W_LEN, W_TFIDF, W_PREFIX = 0.45, 0.40, 0.08, 0.17, 0.10
    CUTOFF = 0.55
    VIA0_BONUS = 0.15        # confiança estrutural do autocompletar
    PREF_TITLE, PREF_WORD = 10, 7

    # gate de plausibilidade (o escudo anti-sufixo)
    MIN_HEAD = 3             # head só conta com >=3 letras (1 letra é ruído)
    SEQ_EXACT = 0.85         # >= isso = quase-idêntico, entra direto
    PREF_SUB = 4             # tamanho do prefixo da query procurado como substring
    SUB_TOL = 2              # max_block >= len(qn)-SUB_TOL = "me contém quase inteiro"

    def __init__(self, db_path=None):
        self._db_path = db_path
        self._titles = []; self._norm_titles = []
        self._tri = {}; self._idf = {}; self._pref = {}
        self._built = False
        self._lock = threading.Lock()
        self._warm = None

    @staticmethod
    def _norm(s):
        s = unicodedata.normalize("NFKD", (s or "").lower())
        s = s.encode("ascii", "ignore").decode("ascii")
        return " ".join(s.replace("_", " ").replace("-", " ").split())

    @staticmethod
    def _trigrams(s):
        s = " " + s + " "
        return {s[i:i+3] for i in range(len(s) - 2)} if len(s) >= 3 else {s}

    def warmup(self):
        if not self._db_path or (self._warm and self._warm.is_alive()):
            return
        self._warm = threading.Thread(target=self._build, daemon=True)
        self._warm.start()

    def _build(self):
        import sys
        try:
            t0 = time.perf_counter()
            conn = sqlite3.connect(self._db_path, check_same_thread=False)
            try:
                rows = conn.execute(
                    "SELECT title t FROM articles "
                    "WHERE title IS NOT NULL "
                    "  AND length(title) BETWEEN 2 AND 90"
                ).fetchall()
            finally:
                conn.close()
            tri, pref = {}, {}
            titles, norms, seen = [], [], set()
            for (t,) in rows:
                t = (t or "").strip(); n = self._norm(t)
                if not n or n in seen:
                    continue
                seen.add(n); idx = len(titles)
                titles.append(t); norms.append(n)
                for tg in self._trigrams(n):
                    tri.setdefault(tg, set()).add(idx)
                for w in ([n] + n.split()):
                    cap = self.PREF_TITLE if w is n else self.PREF_WORD
                    for L in range(2, min(len(w), cap) + 1):
                        pref.setdefault(w[:L], []).append(idx)
            N = len(titles)
            idf = {tg: math.log((N + 1) / (len(p) + 1)) + 1.0
                   for tg, p in tri.items()}
            with self._lock:
                self._titles, self._norm_titles = titles, norms
                self._tri, self._idf, self._pref = tri, idf, pref
                self._built = True
            print(f"[GANESHA] mini-index pronto: {len(titles)} títulos / "
                  f"{len(tri)} trigramas / {len(pref)} prefixos em "
                  f"{(time.perf_counter() - t0) * 1000:.0f}ms", file=sys.stderr)
        except Exception as e:
            import sys
            print(f"[GANESHA] build falhou (não-fatal): {e}", file=sys.stderr)

    # ── UMA passada de SequenceMatcher → todos os sinais ─────────────────
    def _features(self, qn, cn):
        """(seq, cnt, head, maxblk, len_score, tfidf, prefix)."""
        if not qn or not cn:
            return 0.0, 0.0, 0, 0, 0.0, 0.0, 0.0
        sm = SequenceMatcher(None, qn, cn, autojunk=False)
        seq = sm.ratio()
        blocks = sm.get_matching_blocks()         # (i_query, j_cand, n)
        cov = head = maxblk = 0
        for a, _b, n in blocks:
            if n > maxblk:
                maxblk = n
            if a == 0 and n >= self.MIN_HEAD and n > head:
                head = n                          # maior bloco ancorado no início
            cov += n
        cnt = cov / len(qn)
        L = max(len(qn), len(cn))
        len_sc = max(0.0, 1.0 - abs(len(qn) - len(cn)) / L)
        # tfidf (radical raro ancora; sufixo ubíquo some)
        qt, ct = self._trigrams(qn), self._trigrams(cn)
        if qt and ct:
            wi = sum(self._idf.get(t, 1.0) for t in qt & ct)
            wu = sum(self._idf.get(t, 1.0) for t in qt | ct)
            tfidf = wi / wu if wu else 0.0
        else:
            tfidf = 0.0
        # prefixo (começo comum)
        k = 0
        for a, b in zip(qn, cn):
            if a == b:
                k += 1
            else:
                break
        pref = k / L
        return seq, cnt, head, maxblk, len_sc, tfidf, pref

    def _plausible(self, qn, seq, head, maxblk):
        """Gate anti-sufixo: o sufixo-ruído falha nas 4 cláusulas."""
        if seq >= self.SEQ_EXACT:
            return True
        if head >= self.MIN_HEAD:
            return True
        if len(qn) >= self.PREF_SUB and qn[:self.PREF_SUB] in self._norm_titles_cache_or(qn):
            return True
        if maxblk >= max(self.MIN_HEAD, len(qn) - self.SUB_TOL):
            return True
        return False

    # (quebra-ciclo: _plausible precisa do cn p/ a cláusula substring;
    #  repassamos cn explicitamente na chamada real — ver _fuzzy/_explain)
    def _norm_titles_cache_or(self, qn):
        return ""  # placeholder nunca usado; a cláusula usa cn direto abaixo

    def _plausible_with(self, qn, cn, seq, head, maxblk):
        """Gate anti-sufixo reforçado: o bloco máximo deve ser prefixo OU quase-idêntico."""
        # Cláusula 1: quase-idêntico (1 typo no corpo)
        if seq >= self.SEQ_EXACT:
            return True
        # Cláusula 2: começa igual à query (radical ancorado)
        if head >= self.MIN_HEAD:
            return True
        # Cláusula 3: embute o começo da query como substring contígua
        if len(qn) >= self.PREF_SUB:
            words = cn.split()
            if any(w.startswith(qn[:self.PREF_SUB]) for w in words):
                return True
        # Cláusula 4 (REFORÇADA): contém a query quase inteira,
        # MAS o bloco máximo deve estar ancorado no INÍCIO (prefixo, não sufixo).
        # Isso impede que 'ography' (7 letras no fim) passe como "quase inteiro".
        if maxblk >= max(self.MIN_HEAD, len(qn) - self.SUB_TOL):
            # Verifica se o bloco máximo é prefixo (começa em 0)
            # Se maxblk == head, é prefixo; senão é sufixo/miolo → rejeita
            if maxblk == head:
                return True
            # Alternativa: se o título contém a query inteira como substring
            if qn in cn:
                return True
        return False


    def _score_from(self, seq, cnt, len_sc, tfidf, pref):
        return (self.W_SEQ * seq + self.W_CNT * cnt + self.W_LEN * len_sc +
                self.W_TFIDF * tfidf + self.W_PREFIX * pref)

    # ── pré-filtro: ancora nos trigramas de maior IDF (= radical) ────────
    def _prefilter(self, qn, maxcand=400):
        qtri = self._trigrams(qn)
        if not qtri:
            return []
        pool = [t for t in qtri if " " not in t] or list(qtri)
        pf = {}
        for t in pool:
            w = self._idf.get(t, 1.0); post = self._tri.get(t)
            if not post:
                continue
            for idx in post:
                pf[idx] = pf.get(idx, 0.0) + w
        if not pf:
            return []
        if len(pf) > maxcand:
            return [i for i, _ in sorted(pf.items(), key=lambda kv: -kv[1])[:maxcand]]
        return list(pf.keys())

    # ── via 0: autocompletar (exato + relaxado) ──────────────────────────
    def _autocomplete(self, qn, limit):
        hit_k, bucket = 0, None
        for k in range(min(len(qn), self.PREF_TITLE), 1, -1):
            b = self._pref.get(qn[:k])
            if b:
                hit_k, bucket = k, b; break
        if not bucket:
            return []
        uniq = list(dict.fromkeys(bucket))
        if hit_k == len(qn):
            uniq.sort(key=lambda i: (len(self._norm_titles[i]),
                                     self._norm_titles[i].lower()))
        else:
            uniq.sort(key=lambda i: -self._fuzzy(qn, self._norm_titles[i])[0])
        return uniq[:limit]

    def _fuzzy(self, qn, cn):
        seq, cnt, head, maxblk, len_sc, tfidf, pref = self._features(qn, cn)
        return self._score_from(seq, cnt, len_sc, tfidf, pref), \
            (seq, cnt, head, maxblk, len_sc, tfidf, pref)

    # ── consultas públicas ───────────────────────────────────────────────
    def _ensure(self):
        if not self._built:
            if self._warm and self._warm.is_alive():
                self._warm.join(timeout=1.5)
            if not self._built:
                return False
        return True

    def autocomplete(self, query, limit=5):
        """Via 0 em títulos (p/ o dry-run; não vaza índices)."""
        if not self._ensure():
            return []
        qn = self._norm((query or "").strip())
        with self._lock:
            return [self._titles[i] for i in self._autocomplete(qn, limit)] \
                if self._titles else []

    def suggest(self, query, limit=5):
        if not self._ensure():
            return []
        q = (query or "").strip()
        if len(q) < 2:
            return []
        qn = self._norm(q)
        with self._lock:
            if not self._titles:
                return []
            score = {}
            for i in self._autocomplete(qn, limit * 3):     # via0: estrutural
                s, _ = self._fuzzy(qn, self._norm_titles[i])
                score[i] = s + self.VIA0_BONUS
            for i in self._prefilter(qn):                   # via1: fuzzy + gate
                cn = self._norm_titles[i]
                if cn == qn:
                    continue
                seq, cnt, head, maxblk, len_sc, tfidf, pref = self._features(qn, cn)
                if not self._plausible_with(qn, cn, seq, head, maxblk):
                    continue                                # ← sufixo-ruído morre aqui
                s = self._score_from(seq, cnt, len_sc, tfidf, pref)
                if i in score:
                    score[i] = max(score[i], s)
                elif s >= self.CUTOFF:
                    score[i] = s
            ranked = sorted(score.items(),
                            key=lambda kv: (-kv[1], self._norm_titles[kv[0]]))
            return [self._titles[i] for i, _ in ranked[:limit]]

    def explain(self, query, top=8):
        """Ranking FUZY cru + gate (p/ o dry-run)."""
        if not self._ensure():
            return []
        qn = self._norm((query or "").strip())
        rows = []
        with self._lock:
            for i in self._prefilter(qn):
                cn = self._norm_titles[i]
                if cn == qn:
                    continue
                seq, cnt, head, maxblk, len_sc, tfidf, pref = self._features(qn, cn)
                plaus = self._plausible_with(qn, cn, seq, head, maxblk)
                fin = self._score_from(seq, cnt, len_sc, tfidf, pref)
                rows.append((self._titles[i], seq, cnt, head, len_sc,
                             tfidf, pref, fin, plaus))
        rows.sort(key=lambda r: (-(r[7] if r[8] else -1)))   # plausíveis primeiro
        return rows[:top]