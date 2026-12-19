# src/houses/benzaiten_gui/handlers.py
# -*- coding: utf-8 -*-
"""
Handlers — cérebro da GUI do Thotharchive (v5: consolidação Ma'at).
• _strip_css_text    : remove CSS-que-virou-prosa (preserva prosa/comments)
• _extract_title     : recupera o título real do começo do clean_text
• _strip_leading_title: tira o eco "Titulo Titulo" do corpo/snippet
• _clean_text_to_html: re-fluxo + headings + listas + MathML + highlighting
• _latex_to_mathml   : subset LaTeX→MathML (offline, zero JS)
Ma'at: nenhuma ação levanta exceção para a GUI; tudo vira payload + notice.
"""
import re
import logging
from html import escape, unescape as _unescape
from pathlib import Path
from collections import Counter

# ── observabilidade (fallback no-op se o tracker falhar: boot nunca quebra) ──
try:
    from src.houses.benzaiten_gui.error_tracker import fail, log_error
except Exception:
    def fail(action, payload, exc, *, hint=""):
        return {"notice": f"Erro em {action}: {exc}", "results": []}
    def log_error(action, payload, exc, *, hint=""):
        pass

_FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"

# ── ruído de rodapé da Wikipedia (polui snippet) ───────────────────────────
_NOISE = (
    "This article is issued from Wikipedia",
    "The text is available under the Creative Commons",
    "Except where otherwise noted",
    "Identifiers CAS Number",
    "Text is available under the Creative Commons Attribution",
)
_TAIL_MARKERS = (
    "This article is issued from Wikipedia",
    "The text is available under the Creative Commons",
    "Text is available under the Creative Commons",
    "Este artigo é emitido",
    "O texto está disponível sob a licença",
    "Obtido de",
    "Retrieved from",
)

_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9À-ÿ_]+")

def _fts_safe(q):
    """Neutraliza a gramática do FTS5: cada palavra vira frase literal."""
    toks = _FTS_TOKEN_RE.findall(q or " ")
    return " ".join('"%s"' % t.replace('"', '""') for t in toks)

# ── regex defensivo (best-effort; NUNCA podem quebrar o boot) ───────────
class _SafeRe:
    __slots__ = ("_re",)
    def __init__(self, pattern, flags=0):
        try:
            self._re = re.compile(pattern, flags)
        except re.error as _e:
            self._re = None
            logging.getLogger("thoth.gui.handlers").warning(
                "[denoise] regex degradado para no-op (padrão inválido): %s", _e)
    def sub(self, repl, string, count=0):
        return string if self._re is None else self._re.sub(repl, string, count)

def _cre(pattern, flags=0):
    return _SafeRe(pattern, flags)

# ── regex compilados ─────────────────────────────────────────────────────
_CATLINK_TITLE_RE = re.compile(r'title="Category:([^"]+)"', re.I)
_CATLINK_HREF_RE  = re.compile(r'href="[^"]*?Category:([^"#]+)"', re.I)
_FIRSTHEADING_RE  = re.compile(r'<h1[^>]*id=["\']firstHeading["\'][^>]*>(.*?)</h1>', re.I | re.S)
_TITLE_TAG_RE     = re.compile(r'<title>(.*?)</title>', re.I | re.S)
_TAG_STRIP_RE     = re.compile(r'<[^>]+>')
_WIKI_SUFFIX_RE   = re.compile(r'\s[-–—]\s*(Wikipedia|Wikipédia).*$')
_SENT_BREAK       = re.compile(r'(?<=[.!?])(?:\[\d+\])?\s+(?=[A-ZÀ-ÿ])')
_NAV    = re.compile(r"Authority control|Template:\w")
_NAVCAT = re.compile(r"(?<=\s)Category:[A-ZÀ-ÿ]")
_EXT_TAIL    = "external links"
_EXT_WINDOW  = 1500
_EXT_CONFIRM = ("wikisource", "pubmed", "mesh", "national library", "library of medicine")
_EXT_PLUS    = re.compile(r"\w+\w")
_WS    = re.compile(r"[ \t]+")
_WSNL  = re.compile(r"\s+")
_TITLE_DUP = re.compile(r"^([A-Za-zÀ-ÿ][\wÀ-ÿ-'.() ]*?)\s+\1(?=\s)", re.U)
_DEN_HEAD = 6000
_WINDOW_CSS = re.compile(
    r"/\*.*?\*/|[\w.-]+\{[^{}]*\}|@media[^{]*\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", re.S)

_STOPS = {
    # EN
    "this", "in", "a", "an", "the", "it", "its", "for", "from", "these", "those",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "not", "but", "or", "and", "of", "to", "with", "on", "at", "by",
    # PT
    "aqui", "este", "esta", "estes", "estas", "isto", "esse", "essa", "isso",
    "um", "uma", "uns", "umas", "o", "os", "as", "é", "são", "foi", "eram",
    "como", "quando", "onde", "por", "para", "com", "sem", "ou", "e",
    # ruído de cabeçalho Wiki
    "wikipédia", "wikipedia", "wikcionário", "wiktionary",
    "enciclopédia", "encyclopedia", "livre", "free",
}
SEL_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                "0123456789.-#:+~>=*'()")
_CAT_RE = re.compile(r"\bCategory:\s*([A-ZÀ-ÿ][\wÀ-ÿ-']*(?:\s+[A-ZÀ-ÿ][\wÀ-ÿ-']*)?)")
_CAT_SECTION_STOP = {
    "References", "External", "This", "See", "Further", "Notes",
    "Bibliography", "Portal", "Portals", "Category",
}

# ── LaTeX / MathML ───────────────────────────────────────────────────────
_LATEX_LINE_RE  = re.compile(r"\{\\displaystyle[^\n]*\}", re.S)
_LATEX_ENV_RE   = re.compile(r"\\begin\s*\{[^}]+\}.*?\\end\s*\{[^}]*\}", re.S)
_LATEX_BLOCK_RE = re.compile(r"\\begin\s*\{([^}]+)\}.*?\\end\s*\{\1\}", re.S)
_DOLLAR_RE      = re.compile(r"\$(?=[^$\n]*?[\\^_])[^$\n]+?\$")
_LATEX_ECHO_RE = re.compile(
    r"\b(mid|mathbf|mathrm|textit|textnormal|displaystyle|quad|sqrt|frac|sum|int|"
    r"partial|nabla|cdot|times|leq|geq|neq|approx|propto|infty|langle|rangle|"
    r"Rightarrow|leftarrow|operatorname)\b")
_MO_SYMS = {
    'pm': '±', 'mp': '∓', 'cdot': '·', 'times': '×', 'div': '÷',
    'le': '≤', 'leq': '≤', 'ge': '≥', 'geq': '≥', 'ne': '≠', 'neq': '≠',
    'approx': '≈', 'equiv': '≡', 'sim': '∼', 'propto': '∝', 'infty': '∞',
    'to': '→', 'rightarrow': '→', 'leftarrow': '←', 'Rightarrow': '⇒',
    'sum': '∑', 'prod': '∏', 'int': '∫', 'partial': '∂', 'nabla': '∇',
}
_MI_SYMS = {
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'epsilon': 'ε',
    'theta': 'θ', 'kappa': 'κ', 'lambda': 'λ', 'mu': 'μ', 'nu': 'ν',
    'pi': 'π', 'rho': 'ρ', 'sigma': 'σ', 'tau': 'τ', 'phi': 'φ',
    'chi': 'χ', 'psi': 'ψ', 'omega': 'ω', 'Gamma': 'Γ', 'Delta': 'Δ',
    'Sigma': 'Σ', 'Omega': 'Ω',
}
_HEADING_MATH_RE = re.compile(r'[=±≈≤≥×÷∑∏∫√^_\|]')

def _looks_heading_line(line: str) -> bool:
    """Título real: curto, capitalizado, sem pontuação final, sem símbolo de fórmula."""
    if not (3 <= len(line) <= 80):
        return False
    if line.endswith(':'):
        return True
    if not line[0].isupper():
        return False
    if line[-1] in '.!?,;':
        return False
    if "\x01" in line or _HEADING_MATH_RE.search(line):
        return False
    return True

def _is_fragment(s: str) -> bool:
    """Linha curta/fragmento de fórmula → flui no parágrafo anterior."""
    if re.fullmatch(r'\x01[M F]\d+\x01', s):
        return False                      # math de display fica em bloco próprio
    if len(s) <= 2 and s.isalnum():
        return True                       # "Y", "X" — nunca são título
    if _HEADING_MATH_RE.search(s) or '\x01' in s:
        return True
    if len(s) < 40 and not s[0].isupper() and s[-1] not in '.!?,;:':
        return True
    return False

def _is_latex_echo(line: str) -> bool:
    """Linha que é eco tokenizado de fórmula (ruído) — o MathML já renderiza."""
    if "\x01" in line:
        return False
    if _LATEX_ECHO_RE.search(line):
        return True
    toks = line.split()
    if toks and sum(1 for t in toks if len(t) == 1) / len(toks) > 0.4:
        return True
    return False

def _match_braced(text: str, start: int) -> int:
    depth = 0
    i = start
    n = len(text)
    while i < n:
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1

def _stash_display_math(text: str, stash) -> str:
    """Colhe blocos balanceados {\\displaystyle …} — podem atravessar \\n."""
    out = []
    pos = 0
    while True:
        i = text.find("{\\displaystyle", pos)
        if i == -1:
            break
        end = _match_braced(text, i)
        if end == -1:
            break
        out.append(text[pos:i])
        out.append(stash(_latex_to_mathml(text[i:end], True), "M"))
        pos = end
    out.append(text[pos:])
    return "".join(out)

def _latex_to_readable(s: str) -> str:
    s = _LATEX_ENV_RE.sub(lambda m: " " + m.group(0), s)
    for _ in range(3):
        s = re.sub(r"\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"(\1)/(\2)", s)
    s = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"√(\1)", s)
    s = re.sub(r"\\(?:mathbf|mathrm|textit|textnormal|text|underline)\s*\{([^{}]*)\}", r"\1", s)
    for cmd, ch in (("cdot", "·"), ("times", "×"), ("pm", "±"), ("mp", "∓"),
                    ("leq", "≤"), ("le", "≤"), ("geq", "≥"), ("ge", "≥"),
                    ("neq", "≠"), ("ne", "≠"), ("approx", "≈"), ("infty", "∞"),
                    ("sum", "Σ"), ("int", "∫"), ("partial", "∂"), ("pi", "π"),
                    ("alpha", "α"), ("beta", "β"), ("sigma", "σ"), ("mu", "μ"),
                    ("omega", "ω"), ("ldots", "…"), ("cdots", "…"), ("dots", "…")):
        s = re.sub(r"\\" + cmd + r"\b", ch, s)
    s = re.sub(r"\\[a-zA-Z]+", " ", s)
    s = s.replace("&", " ").replace("\\", " ")
    s = re.sub(r"[{}]", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def _latex_to_mathml(src: str, display: bool = False) -> str:
    """Subset LaTeX→MathML (frac/sqrt/sup/sub/gregos/ops). Offline, zero JS."""
    s = re.sub(r"\\(?:begin|end)\{[^}]*\}", " ", src).replace("\\displaystyle", " ")
    s = s.replace("&", " ").replace("\\\\", " ")
    n = len(s)
    pos = 0

    def mesc(t):
        return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def skip_ws():
        nonlocal pos
        while pos < n and s[pos].isspace():
            pos += 1

    def parse_arg():
        nonlocal pos
        skip_ws()
        if pos < n and s[pos] == "{":
            pos += 1
            inner = parse_seq(stop="}")
            pos += 1
            return "<mrow>" + "".join(inner) + "</mrow>"
        m = re.match(r"\\([a-zA-Z]+)", s[pos:])
        if m:
            pos += len(m.group(0))
            return _sym(m.group(1))
        if pos < n:
            ch = s[pos]; pos += 1
            if ch.isdigit(): return f"<mn>{ch}</mn>"
            if ch.isalpha(): return f"<mi>{ch}</mi>"
            return f"<mo>{mesc(ch)}</mo>"
        return "<mrow></mrow>"

    def _sym(name):
        if name in _MO_SYMS: return f"<mo>{_MO_SYMS[name]}</mo>"
        if name in _MI_SYMS: return f"<mi>{_MI_SYMS[name]}</mi>"
        if name in ("frac", "dfrac", "tfrac"):
            return f"<mfrac>{parse_arg()}{parse_arg()}</mfrac>"
        if name == "sqrt":
            return f"<msqrt>{parse_arg()}</msqrt>"
        if name in ("left", "right"):
            return ""
        return f"<mi>{name}</mi>"

    def parse_seq(stop=None):
        nonlocal pos
        out = []
        while pos < n:
            skip_ws()
            if pos >= n: break
            c = s[pos]
            if (stop and c == stop) or c == "}": break
            if c == "{":
                pos += 1
                out.append("<mrow>" + "".join(parse_seq(stop="}")) + "</mrow>")
                pos += 1
                continue
            if c in "^_":
                base = out.pop() if out else "<mrow></mrow>"
                pos += 1
                first = parse_arg()
                sup, sub = (first, None) if c == "^" else (None, first)
                skip_ws()
                if pos < n and s[pos] in "^_":
                    pos += 1
                    second = parse_arg()
                    if s[pos - 1] == "^": sup = second
                    else: sub = second
                if sup and sub: out.append(f"<msubsup>{base}{sub}{sup}</msubsup>")
                elif sup: out.append(f"<msup>{base}{sup}</msup>")
                else: out.append(f"<msub>{base}{sub}</msub>")
                continue
            if c == "\\":
                m = re.match(r"\\([a-zA-Z]+)", s[pos:])
                if m:
                    pos += len(m.group(0)); out.append(_sym(m.group(1))); continue
                m2 = re.match(r"\\(.)", s[pos:])
                pos += len(m2.group(0)) if m2 else 1
                if m2 and m2.group(1) not in "{}":
                    out.append(f"<mo>{mesc(m2.group(1))}</mo>")
                continue
            mnum = re.match(r"\d+(\.\d+)?", s[pos:])
            if mnum:
                out.append(f"<mn>{mnum.group(0)}</mn>"); pos += len(mnum.group(0)); continue
            if c.isalpha():
                out.append(f"<mi>{c}</mi>"); pos += 1; continue
            out.append(f"<mo>{mesc(c)}</mo>"); pos += 1
        return out

    body = "".join(parse_seq())
    tag = '<math display="block">' if display else "<math>"
    return tag + body + "</math>"

# ── utilitários de extração ──────────────────────────────────────────────
def harvest_categories_from_html(html: str) -> list:
    if not html:
        return []
    cats = _CATLINK_TITLE_RE.findall(html) or _CATLINK_HREF_RE.findall(html)
    seen, out = set(), []
    for c in cats:
        c = _TAG_STRIP_RE.sub("", c).strip()
        if c and c.lower() not in seen:
            seen.add(c.lower())
            out.append(c)
    return out

def harvest_title_from_html(html: str) -> str:
    if not html:
        return " "
    m = _FIRSTHEADING_RE.search(html)
    if m:
        t = _TAG_STRIP_RE.sub(" ", m.group(1)).strip()
        if t:
            return t
    m = _TITLE_TAG_RE.search(html)
    if m:
        t = _TAG_STRIP_RE.sub(" ", m.group(1)).strip()
        t = _WIKI_SUFFIX_RE.sub(" ", t).strip()
        if t:
            return t
    return " "

def _extract_categories(clean_text: str) -> list:
    cats = []
    for m in _CAT_RE.finditer(clean_text or ""):
        toks = m.group(1).strip().split()
        if not toks or toks[0] in _CAT_SECTION_STOP:
            continue
        if len(toks) > 1 and toks[1] in _CAT_SECTION_STOP:
            toks = toks[:1]
        cats.append(" ".join(toks))
    seen, out = set(), []
    for c in cats:
        if c.lower() not in seen:
            seen.add(c.lower())
            out.append(c)
    return out

# ── utilitários de apresentação ──────────────────────────────────────────
def _clean_window(s: str) -> str:
    return _WSNL.sub(" ", _WINDOW_CSS.sub(" ", s)).strip()

def _strip_css_text(text: str) -> str:
    """Remove CSS-que-virou-prosa em UMA passada O(N). Preserva prosa/comments."""
    if not text or "/*" not in text:
        return text
    out = []
    n = len(text)
    i = 0
    in_css = False
    while i < n:
        if text[i:i + 2] == "/*":
            j = text.find("*/", i + 2)
            if j == -1:
                if not in_css:
                    out.append(text[i:])
                break
            head = text[i + 2:j].lstrip()[:5].lower()
            if head.startswith("start"):
                in_css = True
            elif head.startswith("end"):
                in_css = False
            else:
                out.append(text[i:j + 2])   # comentário comum (código): preserva
            i = j + 2
            continue
        if in_css:
            i += 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)   # ← chars já carregam os próprios espaços

def _looks_like_css_block(block: str) -> bool:
    return ":" in block

def _trim_css_selector(out: list) -> None:
    while out:
        ch = out[-1]
        if ch in " \t\n\r":
            out.pop()
            return
        if ch == ")":
            out.pop()
            depth = 1
            while out and depth:
                p = out.pop()
                if p == ")":
                    depth += 1
                elif p == "(":
                    depth -= 1
            continue
        if ch in SEL_CHARS:
            out.pop()
            continue
        return

def _strip_css_blocks(text: str) -> str:
    if not text or "{" not in text:
        return text
    out = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] != "{":
            out.append(text[i])
            i += 1
            continue
        depth = 1
        j = i + 1
        while j < n and depth:
            c = text[j]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            j += 1
        if depth != 0:
            out.append(text[i:])
            break
        block = text[i + 1:j - 1]
        if _looks_like_css_block(block):
            _trim_css_selector(out)
            out.append(" ")
            i = j
        else:
            out.append(text[i:j])
            i = j
    return "".join(out)

_AUTH_TAIL   = "authority control databases"
_TAIL_WINDOW = 2200
_CAT_WINDOW  = 700
_TMPL_WINDOW = 900

def _trim_wiki_tailnav(text: str) -> str:
    if not text:
        return text
    low = text.lower()
    cut = len(text)
    p = low.rfind(_AUTH_TAIL)
    if p != -1 and (len(text) - p) <= _TAIL_WINDOW and p < cut:
        cut = p
    for m in re.finditer(r"\bCategory:[A-ZÀ-ÿ]", text):
        if (len(text) - m.start()) <= _CAT_WINDOW and m.start() < cut:
            cut = m.start()
    tm_start = max(0, len(text) - _TMPL_WINDOW)
    if text[tm_start:].count("Template:") >= 2:
        first = text.find("Template:", tm_start)
        if first != -1 and first < cut:
            cut = first
    p = low.rfind(_EXT_TAIL)
    if p != -1 and (len(text) - p) <= _EXT_WINDOW and p < cut:
        ahead = text[p + len(_EXT_TAIL): p + len(_EXT_TAIL) + 220]
        ahead_low = ahead.lower()
        if _EXT_PLUS.search(ahead) or any(k in ahead_low for k in _EXT_CONFIRM):
            cut = p
    if cut == len(text):
        return text
    return text[:cut].rstrip()

def _trim_wiki_tail(text: str) -> str:
    if not text:
        return text
    low = text.lower()
    cut = len(text)
    for m in _TAIL_MARKERS:
        p = low.find(m.lower())
        if p != -1 and p < cut:
            cut = p
    if cut == len(text):
        return text
    return text[:cut].rstrip()

def _extract_title(cleaned: str) -> str:
    toks = (cleaned or " ").split()[:12]
    if not toks:
        return " "
    norm = [t.lower().strip(".,;:()[]  ") for t in toks]
    for k in range(min(5, len(norm) // 2), 0, -1):
        if norm[:k] == norm[k:2 * k]:
            return " ".join(toks[:k])
    for i, t in enumerate(norm):
        if t in _STOPS and i >= 1:
            return " ".join(toks[:i])
    return " ".join(toks[:6])

def _strip_leading_title(text: str, title: str) -> str:
    t = (title or " ").strip()
    if not t:
        return text
    pat = re.compile(
        r"^\s*(?:" + re.escape(t) + r")(?:\s+" + re.escape(t) + r"(?=\s|$))+\s*",
        re.I,
    )
    return pat.sub(" ", text, count=1).strip()

def _esc(s: str) -> str:
    return s.replace("<", "&lt;").replace(">", "&gt;")

def _snippet(text: str, query: str, window: int = 150) -> str:
    clean = text or ""
    q = (query or "").strip()
    if not q:
        return _clean_window(_WSNL.sub(" ", clean)[:window * 2])
    m = re.search(re.escape(q), clean, re.IGNORECASE)
    if not m:
        head = _WSNL.sub(" ", clean)[:window * 2]
        return _clean_window(head) + ("…" if len(clean) > window * 2 else "")
    s, e = max(0, m.start() - window), min(len(clean), m.end() + window)
    frag = _clean_window(clean[s:e])
    for n in _NOISE:
        frag = frag.replace(n, "")
    frag = _WSNL.sub(" ", frag).strip()
    return ("…" if s else "") + frag + ("…" if e < len(clean) else "")

# ── Highlighting e palavras-chave ────────────────────────────────────────
_STOP_WORDS_KW = _STOPS | {
    "also", "other", "many", "more", "most", "some", "such", "than", "that",
    "them", "then", "there", "these", "they", "this", "those", "which",
    "while", "where", "when", "what", "who", "whom", "why", "how", "all",
    "each", "every", "both", "few", "less", "much", "several", "any",
    "another", "own", "same", "so", "too", "very", "just", "only",
    "about", "above", "after", "again", "against", "am", "are",
    "because", "before", "being", "below", "between", "but", "by",
    "could", "did", "do", "does", "doing", "down", "during", "further",
    "here", "into", "it", "its", "itself", "let", "may", "might",
    "must", "my", "myself", "need", "no", "nor", "not", "now", "of",
    "off", "once", "over", "own", "rather", "shall", "should", "since",
    "still", "through", "to", "too", "under", "until", "up", "upon",
    "us", "use", "used", "using", "via", "we", "well", "were", "will",
    "with", "within", "without", "would", "you", "your", "yours",
    "yourself", "yourselves", "one", "two", "three", "four", "five",
    "six", "seven", "eight", "nine", "ten", "first", "second", "third",
    "new", "old", "long", "short", "large", "small", "great", "little",
    "good", "bad", "high", "low", "right", "left", "early", "late",
    "young", "important", "different", "common", "public", "private",
    "possible", "available", "known", "based", "called", "used", "including",
}

_FORMULA_RE = re.compile(
    r'([^\s<>=±≈≤≥×÷"&;\n\x01]{1,40}\s*[=±≈≤≥×÷]\s*'
    r'[^\s<>=±≈≤≥×÷"&;\n\x01]{1,40})')
_LATEX_STASH_RE = re.compile(r"⟦(.*?)⟧", re.S)
_MATH_STASH_RE  = re.compile(r"<math\b.*?</math>", re.I | re.S)
_BLOCK_TAG_RE = re.compile(
    r'</?(?:p|div|li|h[1-6]|tr|td|th|br|hr|section|article|blockquote|ul|ol|'
    r'table|thead|tbody|tfoot|dd|dt|pre|figure|figcaption|nav|header|footer|main)\b[^>]*/?>',
    re.I)

def _esc_latex(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def _dress_formulas(html: str) -> str:
    return _FORMULA_RE.sub(r'<span class="formula">\1</span>', html)

def _restore_formulas(html: str, stashes) -> str:
    html = _dress_formulas(html)
    for i, (kind, content) in enumerate(stashes):
        token = "\x01%s%d\x01" % (kind, i)
        if kind == "F":
            html = html.replace(token, f'<span class="formula">{content}</span>')
        else:
            html = html.replace(token, content)   # MathML: o Chromium renderiza
    return html

def _extract_keywords(text: str, top_n: int = 8) -> list:
    words = re.findall(r'\b[a-zA-ZÀ-ÿ]{4,}\b', text.lower())
    filtered = [w for w in words if w not in _STOP_WORDS_KW]
    return [w for w, _ in Counter(filtered).most_common(top_n)]

def _highlight_search(text: str, query: str) -> str:
    if not query:
        return text
    pattern = r'\b(' + re.escape(query) + r')\b'
    return re.sub(pattern, r"<mark>\1</mark>", text, flags=re.IGNORECASE)

def _highlight_keywords(text: str, keywords: list) -> str:
    if not keywords:
        return text
    pattern = r'\b(' + '|'.join(re.escape(k) for k in keywords) + r')\b'
    return re.sub(pattern, r'<span class="kw">\1</span>', text, flags=re.IGNORECASE)

def _dedupe_echo(t: str) -> str:
    toks = (t or "").split()
    n = len(toks)
    if n >= 2 and n % 2 == 0 and toks[:n // 2] == toks[n // 2:]:
        return " ".join(toks[:n // 2])
    return t

def _clean_text_to_html(text: str, show_raw: bool = False,
                        search_query: str = None, highlight_keywords: bool = False) -> str:
    text = (text or "").strip()
    if not text:
        return "<p><em>Stub ou redirect sem corpo no ZIM.</em></p>"

    stashes = []
    def _stash(content: str, kind: str) -> str:
        stashes.append((kind, content))
        return "\x01%s%d\x01" % (kind, len(stashes) - 1)

    # 0) colhe fórmulas como MathML ANTES de qualquer heurística de linha
    text = _LATEX_BLOCK_RE.sub(lambda m: _stash(_latex_to_mathml(m.group(0), True), "M"), text)
    text = _stash_display_math(text, _stash)
    text = _DOLLAR_RE.sub(lambda m: _stash(_latex_to_mathml(m.group(0)), "M"), text)
    has_math = any(k == "M" for k, _ in stashes)   # ← depois dos stashes

    keywords = _extract_keywords(text, top_n=8) if highlight_keywords else []
    if highlight_keywords and keywords:
        text = _highlight_keywords(text, keywords)
    if search_query:
        text = _highlight_search(text, search_query)

    # ── modo Raw: parágrafos longos ─────────────────────────────────────
    if show_raw:
        par_min = 1100
        sents = _SENT_BREAK.split(text)
        paras, buf, n = [], [], 0
        for s in sents:
            s = _WSNL.sub(" ", s).strip()
            if not s:
                continue
            buf.append(s)
            n += len(s)
            if n >= par_min:
                paras.append(" ".join(buf))
                buf, n = [], 0
        if buf:
            paras.append(" ".join(buf))
        paras = [p for p in paras if len(p) > 1]
        if not paras:
            return "<p><em>Sem conteúdo.</em></p>"
        return _restore_formulas("\n".join(f"<p>{p}</p>" for p in paras), stashes)

    # ── re-fluxo: funde fragmentos curtos ANTES de detectar headings ────
    lines = []
    for ln in text.split('\n'):
        s = ln.strip()
        if s and lines and _is_fragment(s) and not _looks_heading_line(lines[-1].strip()):
            lines[-1] = (lines[-1] + " " + s).strip()
        else:
            lines.append(ln)
    # (NÃO refazer text.split('\n') aqui — o re-fluxo acima é a fonte da verdade)

    # ── modo Formatado: imune ao split plague ──────────────────────────
    html_parts = []
    in_list = False
    list_items = []
    current_para = []
    para_len = 0
    PAR_TETO = 900

    def flush_para():
        nonlocal para_len
        para_text = _WSNL.sub(" ", " ".join(current_para)).strip()
        if len(para_text) > 3:
            html_parts.append(f"<p>{para_text}</p>")
        para_len = 0

    def flush_list():
        html_parts.append('<ul>' + ''.join(f'<li>{i}</li>' for i in list_items) + '</ul>')

    for line in lines:
        line = line.strip()
        if not line:
            continue                      # ← SPLIT PLAGUE: vazia = espaço, nunca quebra
        if has_math and _is_latex_echo(line):
            continue                      # eco tokenizado de LaTeX: MathML já renderiza
        if re.fullmatch(r'\x01M\d+\x01', line):
            if current_para:
                flush_para(); current_para = []
            if in_list and list_items:
                flush_list(); in_list = False; list_items = []
            html_parts.append(f'<p style="text-align:center;margin:1em 0">{line}</p>')
            continue
        if _looks_heading_line(line):
            if in_list and list_items:
                flush_list(); in_list = False; list_items = []
            if current_para:
                flush_para(); current_para = []
            html_parts.append(f"<h2>{line.rstrip(':').strip()}</h2>")
            continue
        is_list_item = (line.startswith('•') or line.startswith('*') or
                        line.startswith('-') or re.match(r'^\d+[\.\)]', line))
        if is_list_item:
            if current_para:
                flush_para(); current_para = []
            if not in_list:
                in_list = True
            list_items.append(re.sub(r'^(•|\*|-|\d+[\.\)])\s*', '', line).strip())
        else:
            if in_list and list_items:
                flush_list(); in_list = False; list_items = []
            current_para.append(line)
            para_len += len(line)
            if para_len >= PAR_TETO:
                flush_para(); current_para = []
    if in_list and list_items:
        flush_list()
    if current_para:
        flush_para()
    if not html_parts:
        return "<p><em>Sem conteúdo.</em></p>"
    return _restore_formulas("\n".join(html_parts), stashes)

def _reader_doc(body_html: str, article_css: str, title: str = " ") -> str:
    head_title = _esc(title) if title else "Artigo"
    return (
        "<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
        f"<title>{head_title}</title><style>{article_css}</style></head>"
        f"<body><article class=\"reader\">{body_html}</article></body></html>"
    )

def _load_article_css() -> str:
    css_path = _FRONTEND_DIR / "styles" / "article.css"
    try:
        return css_path.read_text(encoding="utf-8")
    except OSError:
        return ("body{margin:0;background:#16131b}.reader{max-width:720px;margin:0 auto;"
                "padding:30px 34px 80px;font-family:'Segoe UI',sans-serif;color:#d6dce6;"
                "font-size:15.5px;line-height:1.72}.reader p{margin:.7em 0}")

# ── modo demonstração (banco ausente) ────────────────────────────────────
_DEMO = [
    {"id": 8335, "title": "Oxide", "path": "off_65999412_8335", "raw_size": 27955,
     "text": "Oxide. An oxide is a chemical compound containing at least one oxygen atom "
             "and one other element in its chemical formula. Most of the Earth's crust "
             "consists of oxides."},
    {"id": 4741, "title": "Suboxide", "path": "off_38370035_4741", "raw_size": 16384,
     "text": "Suboxide. Suboxides are a class of oxides wherein the electropositive element "
             "is in excess relative to the normal oxides."},
    {"id": 4189, "title": "Iron oxide", "path": "off_34004494_4189", "raw_size": 25600,
     "text": "Iron oxide. Iron oxides are chemical compounds composed of iron and oxygen. "
             "They are inexpensive, strongly colored, and nontoxic."},
]

# ── fábrica de handlers ─────────────────────────────────────────────────
def make_handlers(db_path: str = None, dict_path: str = None):
    article_css = _load_article_css()
    searcher = None
    notice = None
    _sugg_idx = None
    try:
        from src.houses.benzaiten_gui.ganesha_index import SuggestionIndex
        if db_path and Path(db_path).exists():
            _sugg_idx = SuggestionIndex(db_path)
            _sugg_idx.warmup()
    except Exception as e:
        logging.warning(f"[GANESHA] não inicializado: {e}")
        _sugg_idx = None
    try:
        from src.houses.thoth_engine.searcher import NexusSearcher
        if db_path and Path(db_path).exists():
            searcher = NexusSearcher(db_path, dict_path)
        else:
            notice = "Banco não localizado — modo demonstração."
    except Exception as e:
        notice = f"Busca offline (demo): {type(e).__name__}"

    def search(payload):
        q = ((payload or {}).get("query") or "").strip()
        limit = int((payload or {}).get("limit") or 20)
        out = {"notice": notice} if notice else {}
        if not q:
            return {**out, "results": []}
        if searcher is None:
            ql = q.lower()
            pool = [r for r in _DEMO if ql in (r["title"] + " " + r["text"]).lower()] or _DEMO
            results = []
            for r in pool[:limit]:
                body = _strip_leading_title(r["text"], r["title"])
                results.append({
                    "id": r["id"], "title": r["title"], "path": r["path"],
                    "raw_size": r["raw_size"], "snippet": _snippet(body, q)
                })
            return {**out, "results": results}
        match_q = _fts_safe(q)
        if not match_q:
            return {**out, "results": [], "suggestions": []}
        try:
            rows = searcher.conn.execute(
                "SELECT a.id, a.path, a.title, a.compressed_content, a.raw_size, f.rank "
                "FROM articles_fts f JOIN articles a ON a.id = f.rowid "
                "WHERE articles_fts MATCH ? ORDER BY f.rank LIMIT ?",
                (match_q, limit),
            ).fetchall()
        except Exception as e:
            return {**out, **fail("search", payload, e, hint="FTS5 MATCH / schema v8")}
        if not rows:
            suggestions = []
            if _sugg_idx is not None:
                try:
                    suggestions = _sugg_idx.suggest(q, limit=5)
                except Exception:
                    suggestions = []
            return {**out, "results": [], "suggestions": suggestions}
        results = []
        for row in rows:
            decompression_error = None
            try:
                raw = decompress_blob(row["compressed_content"])
            except Exception as e:
                raw = ""
                decompression_error = str(e)
                logging.exception("[THOTH.GUI] falha ao descomprimir resultado %s", row["id"])
            den = _strip_css_text(raw)
            den = _strip_css_blocks(den)
            den = _trim_wiki_tail(den)
            den = _trim_wiki_tailnav(den)
            title = _dedupe_echo(_extract_title(den) or row["title"] or "Sem título")
            body = _strip_leading_title(den, title)
            cats_list = _extract_categories(den) or harvest_categories_from_html(raw)
            result = {
                "id": row["id"], "title": title, "path": row["path"],
                "raw_size": row["raw_size"], "categories": cats_list,
                "snippet": _snippet(body, q),
            }
            if decompression_error:
                result["decompression_error"] = decompression_error
            results.append(result)
        return {**out, "results": results}

    def get_article(payload):
        aid = int((payload or {}).get("id") or 0)
        show_raw = bool((payload or {}).get("raw", False))
        search_query = (payload or {}).get("query", "")
        if searcher is None:
            r = next((x for x in _DEMO if x["id"] == aid), _DEMO[0])
            body = _clean_text_to_html(
                _strip_leading_title(r["text"], r["title"]),
                show_raw=show_raw, search_query=search_query, highlight_keywords=True)
            return {"id": r["id"], "title": r["title"], "path": r["path"],
                    "raw_size": r["raw_size"],
                    "html": _reader_doc(body, article_css, r["title"])}
        try:
            row = searcher.conn.execute(
                "SELECT title, path, raw_size, compressed_content "
                "FROM articles WHERE id = ?", (aid,)
            ).fetchone()
        except Exception as e:
            log_error("get_article", payload, e, hint=f"id={aid} fetch")
            return {"id": aid, "title": f"REF {aid}", "path": "", "raw_size": 0,
                    "html": _reader_doc(f"<p>Erro: {_esc(str(e))}</p>", article_css, "")}
        if not row:
            return {"id": aid, "title": f"REF {aid}", "path": "", "raw_size": 0,
                    "html": _reader_doc("<p>Artigo não encontrado.</p>", article_css, "")}
        try:
            raw = decompress_blob(row["compressed_content"])
        except Exception as e:
            log_error("get_article", payload, e, hint=f"id={aid} decompress")
            return {"id": aid, "title": row["title"] or f"REF {aid}",
                    "path": row["path"], "raw_size": row["raw_size"],
                    "error": str(e),
                    "html": _reader_doc(
                        f"<p>Falha na descompressão: {_esc(str(e))}</p>",
                        article_css, row["title"] or "")}
        title = _dedupe_echo(row["title"] or f"REF {aid}")
        if raw.lstrip()[:1] == "<":
            if show_raw:
                return {"id": aid, "title": title, "path": row["path"],
                        "raw_size": row["raw_size"],
                        "html": _reader_doc(raw, article_css, title)}
            den = _strip_css_text(raw)
            den = _strip_css_blocks(den)
            den = _trim_wiki_tail(den)
            den = _trim_wiki_tailnav(den)
            title = _dedupe_echo(_extract_title(den) or title)
            body = _clean_text_to_html(
                _strip_leading_title(den, title),
                show_raw=False, search_query=search_query, highlight_keywords=True)
            return {"id": aid, "title": title, "path": row["path"],
                    "raw_size": row["raw_size"],
                    "html": _reader_doc(body, article_css, title)}
        den = _strip_css_text(raw)
        den = _strip_css_blocks(den)
        den = _trim_wiki_tail(den)
        den = _trim_wiki_tailnav(den)
        title = _dedupe_echo(_extract_title(den) or title)
        body = _clean_text_to_html(
            _strip_leading_title(den, title),
            show_raw=show_raw, search_query=search_query, highlight_keywords=True)
        return {"id": aid, "title": title, "path": row["path"],
                "raw_size": row["raw_size"],
                "html": _reader_doc(body, article_css, title)}

    def stats(payload):
        if searcher is None:
            return {"count": len(_DEMO), "raw_mb": 0.0,
                    **({"notice": notice} if notice else {})}
        try:
            row = searcher.conn.execute("SELECT COUNT(*) c FROM articles").fetchone()
            count = row["c"] or 0
            db_path = Path(searcher.db_path)
            db_size_mb = db_path.stat().st_size / 1048576.0 if db_path.exists() else 0.0
            return {"count": count, "raw_mb": round(db_size_mb * 3.5, 1)}
        except Exception:
            return {"count": 0, "raw_mb": 0.0}

    def decompress_blob(blob):
        if searcher is None:
            raise RuntimeError("Banco indisponível; descompressão não pode ser executada.")
        from src.houses.thoth_engine.pattern_codec import decompress as pattern_decompress
        return pattern_decompress(blob, searcher.dctx)

    return {
        "search": search,
        "get_article": get_article,
        "stats": stats,
        "_decompress": decompress_blob,
    }