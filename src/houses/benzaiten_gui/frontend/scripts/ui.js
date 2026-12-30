/* scripts/ui.js — render, toggle de view, leitor, stats, mock (camada 2) */
window.ThothUI = (function () {
  const $ = function (s, r) { return (r || document).querySelector(s); };
  const el = {};

  /* ── helpers ─────────────────────────────────────────────────────────── */
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function kb(n) { return n ? (n / 1024).toFixed(1) + " KB" : "—"; }
  function hash(s) {
    let h = 0; s = String(s);
    for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0;
    return h;
  }

  const EMOJI = [
    [/oxid|chem|acid|element|atom|mol|reaction|compound|oxide/i, "⚗️"],
    [/algorithm|complex|comput|program|python|software|network|data|crypt/i, "💻"],
    [/theorem|function|number|equation|matrix|calculus|geometr|algebra|ackermann/i, "📐"],
  ];

  function thumbFor(title, id, categories) {
    let glyph = "📄";
    if (categories && categories.length > 0) {
      var catStr = categories.join(' ').toLowerCase();
      if (/chem|acid|element|oxid|compound|reaction/i.test(catStr)) glyph = "⚗️";
      else if (/math|theorem|function|number|equation|algebra/i.test(catStr)) glyph = "📐";
      else if (/comput|algorithm|software|network|data/i.test(catStr)) glyph = "💻";
      else if (/phys|quantum|relativ|mechan|thermo/i.test(catStr)) glyph = "⚛️";
      else if (/bio|cell|organ|genet|ecolog|protein/i.test(catStr)) glyph = "🧬";
      else if (/water|aerosol|fire|gas/i.test(catStr)) glyph = "🌊";
    }
    if (glyph === "📄") {
      for (const e of EMOJI) if (e[0].test(title)) { glyph = e[1]; break; }
    }
    return { glyph: glyph, cls: "th-" + (Math.abs(hash(id)) % 4) };
  }

  function highlight(text, q) {
    var safe = esc(text == null ? "" : text);
    q = (q || "").trim();
    if (!q) return safe;
    var qHtml = esc(q);
    var re = qHtml.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    if (!re) return safe;
    try {
      return safe.replace(new RegExp(re, "gi"), function (m) {
        return '<mark class="hl">' + m + "</mark>";
      });
    } catch (e) { return safe; }
  }

  /* ── dataset mock (preview sem backend) ──────────────────────────────── */
  const MOCK = [
    { id: 8335, title: "Oxide", path: "off_65999412_8335", raw_size: 27955, tag: ["Química", "orange"], snippet: "…e other element in its chemical formula. \"Oxide\" itself is the dianion of oxygen…" },
    { id: 4741, title: "Suboxide", path: "off_38370035_4741", raw_size: 16384, tag: ["Química", "orange"], snippet: "Suboxides are a class of oxides wherein the electropositive element is in excess…" },
    { id: 4189, title: "Iron oxide", path: "off_34004494_4189", raw_size: 25600, tag: ["Química", "orange"], snippet: "Iron oxides are chemical compounds composed of iron and oxygen…" },
    { id: 4346, title: "Cobalt oxide nanoparticle", path: "off_35286364_4346", raw_size: 26521, tag: ["Química", "pink"], snippet: "Cobalt oxide nanoparticles are particles of cobalt oxide with a diameter below 100 nm…" },
    { id: 5308, title: "Liquid carbon dioxide", path: "off_42627840_5308", raw_size: 20070, tag: ["Química", "blue"], snippet: "Liquid carbon dioxide refers to the liquid state of carbon dioxide…" },
    { id: 254, title: "Metalloid", path: "off_108492114_254", raw_size: 89400, tag: ["Química", "pink"], snippet: "A metalloid is a type of chemical element which has properties in between…" },
    { id: 778, title: "Ackermann function", path: "off_7780001_778", raw_size: 8900, tag: ["Matemática", "blue"], snippet: "The Ackermann function is one of the simplest and earliest-discovered examples…" },
    { id: 4471, title: "Computational complexity", path: "off_44710000_4471", raw_size: 43110, tag: ["Computação", "green"], snippet: "Computational complexity theory focuses on classifying computational problems…" },
    { id: 961, title: "Fake news website", path: "off_9610000_961", raw_size: 56200, tag: ["Geral", "green"], snippet: "Fake news websites, also known as hoax news sites, are websites that intentionally publish fake news…" },
  ];

  function mockBody(r) {
    return "<h1>" + esc(r.title) + "</h1>" +
      "<p>" + esc(r.title) + " — " + esc(r.snippet) + "</p>" +
      "<p>Este é um corpo de leitura de demonstração, renderizado dentro de um " +
      "<code>iframe sandbox</code> para isolar o CSS do artigo do CSS do aplicativo.</p>" +
      "<h2>Propriedades</h2><table>" +
      "<tr><th>REF</th><td>" + r.id + "</td></tr>" +
      "<tr><th>Caminho</th><td>" + esc(r.path) + "</td></tr>" +
      "<tr><th>Tamanho</th><td>" + kb(r.raw_size) + "</td></tr>" +
      "</table>" +
      "<blockquote>O conhecimento offline é soberano: nenhuma chamada de rede, nenhum rastreador.</blockquote>";
  }

  const READER_CSS = "body{margin:0;background:#16131b}.reader{max-width:720px;margin:0 auto;padding:30px 34px 80px;font-family:'Segoe UI',sans-serif;color:#d6dce6;font-size:15.5px;line-height:1.72}.reader h1,.reader h2{font-family:'Bahnschrift','Segoe UI Semibold',sans-serif;color:#eef2f7}.reader h1{border-bottom:1px solid #34303b;padding-bottom:.3em}.reader a{color:#5fd08a}.reader code{background:#232029;color:#E38D53;padding:.1em .4em;border-radius:4px}.reader table{border-collapse:collapse}.reader th,.reader td{border:1px solid #34303b;padding:6px 10px}.reader th{background:#232029}.reader blockquote{border-left:3px solid #26bc5f;margin:.8em 0;padding:.2em 1em;color:#aeb6c2}";

  function readerDoc(bodyHtml) {
    return "<!DOCTYPE html><html><head><meta charset='UTF-8'><style>" +
      READER_CSS + "</style></head><body><div class='reader'>" +
      bodyHtml + "</div></body></html>";
  }

  function installMock() {
    window.__mock_handler__ = function (action, p) {
      if (action === "stats") return { count: 23055, raw_mb: 177.5 };
      if (action === "get_article") {
        const r = MOCK.filter(function (x) { return x.id === Number(p.id); })[0] || MOCK[0];
        return { id: r.id, title: r.title, path: r.path, raw_size: r.raw_size, html: readerDoc(mockBody(r)) };
      }
      if (action === "get_article_raw") {
        const r = MOCK.filter(function (x) { return x.id === Number(p.id); })[0] || MOCK[0];
        return { title: r.title, content: r.snippet + " (mock raw content)", raw_size: r.raw_size };
      }
      const q = (p.query || "").toLowerCase();
      const list = q ? MOCK.filter(function (r) {
        return (r.title + " " + r.snippet).toLowerCase().indexOf(q) >= 0;
      }) : MOCK;
      return { results: list.length ? list : MOCK, notice: "modo preview (sem backend)" };
    };
  }

  /* ── render ──────────────────────────────────────────────────────────── */
  function cardHtml(r, i, q) {
    var t = thumbFor(r.title, r.id, r.categories);
    var tagsHtml = '';
    if (r.categories && r.categories.length > 0) {
      tagsHtml = '<div class="card-tags">' +
        r.categories.slice(0, 3).map(function (c) {
          return '<span class="tag">' + esc(c.replace(/_/g, ' ')) + '</span>';
        }).join('') + '</div>';
    }
    var tag = r.tag || ["Acervo", "green"];
    return '<article class="card ' + t.cls + '" data-id="' + r.id + '" style="animation-delay:' + (i * 40) + 'ms">' +
      '<div class="card-thumb">' + t.glyph + '</div>' +
      '<div class="card-body">' +
        '<div class="card-ref">REF ' + esc(r.id) + ' · ' + esc(r.path) + '</div>' +
        '<h3 class="card-title">' + esc(r.title) + '</h3>' +
        '<p class="card-snippet">' + highlight(r.snippet, q) + '</p>' +
        tagsHtml +
        '<div class="card-foot">' +
          '<span class="chip chip-' + tag[1] + '">' + esc(tag[0]) + '</span>' +
          '<span class="card-size">' + kb(r.raw_size) + '</span>' +
        '</div>' +
      '</div>' +
    '</article>';
  }

  function renderResults(list, q) {
    el.lastQuery = q;
    el.empty.hidden = true; el.results.hidden = false;
    if (!list || !list.length) {
      el.results.innerHTML = '<section class="empty"><div class="empty-glyph">🔍</div>' +
        '<h2>Nenhum resultado</h2><p>Tente outro termo ou verifique a ortografia.</p></section>';
      _reveal(); return;
    }
    el.results.innerHTML = list.map(function (r, i) { return cardHtml(r, i, q); }).join("");
    _reveal();
  }

  function _reveal() {
    el.results.classList.remove("enter");
    void el.results.offsetWidth;
    el.results.classList.add("enter");
  }

  function showSkeleton(n) {
    n = n || 9;
    el.empty.hidden = true; el.results.hidden = false;
    let h = "";
    for (let i = 0; i < n; i++)
      h += '<div class="card skeleton" style="animation-delay:' + (i * 50) + 'ms">' +
           '<div class="sk-thumb"></div><div class="sk-body"><div class="sk-line"></div><div class="sk-line short"></div></div></div>';
    el.results.innerHTML = h; _reveal();
  }

  function showEmpty() { el.empty.hidden = false; el.results.hidden = true; el.results.innerHTML = ""; }

  function setTitle(text, count) {
    el.title.firstChild.textContent = text + " ";
    el.count.textContent = count || "";
  }

  /* ── view switch ─────────────────────────────────────────────────────── */
  function setView(mode) {
    el.content.dataset.view = mode;
    el.switch.dataset.view = mode;
    document.querySelectorAll(".view-btn").forEach(function (b) {
      const on = b.dataset.view === mode;
      b.classList.toggle("active", on); b.setAttribute("aria-pressed", on);
    });
    try { localStorage.setItem("thoth_view", mode); } catch (e) {}
  }

  /* ── leitor + modo RAW ───────────────────────────────────────────────── */
  var _viewerMode = 'clean';
  var _rawCache = {};

  function openArticle(id, cardNode) {
    el.vTitle.textContent = cardNode ? cardNode.querySelector(".card-title").textContent : "Carregando…";
    el.viewer.hidden = false;
    el.currentId = Number(id);
    _viewerMode = 'clean';
    resetModeButtons();

    dx_send("get_article", { id: el.currentId, raw: false, query: el.lastQuery || "" })
      .then(function (p) {
        el.vTitle.textContent = p.title || ("REF " + id);
        el.vMeta.textContent = "REF " + id + " · " + kb(p.raw_size) + " · " + (p.path || "") +
          (p.category ? " · " + p.category : "") + (p.source ? " · 📚 " + p.source : "");
        renderRelated(p);
        el.frame.srcdoc = p.html;
      })
      .catch(function () { el.frame.srcdoc = "<p>Erro ao carregar o artigo.</p>"; });
  }

  function resetModeButtons() {
    var btnClean = document.getElementById('btn-mode-clean');
    var btnRaw = document.getElementById('btn-mode-raw');
    if (btnClean) { btnClean.classList.add('active'); btnClean.classList.remove('raw-active'); }
    if (btnRaw) { btnRaw.classList.remove('raw-active'); btnRaw.classList.remove('active'); }
  }

  function switchViewerMode(mode) {
    _viewerMode = mode;
    var btnClean = document.getElementById('btn-mode-clean');
    var btnRaw = document.getElementById('btn-mode-raw');
    if (btnClean) {
      btnClean.classList.toggle('active', mode === 'clean');
      btnClean.classList.remove('raw-active');
    }
    if (btnRaw) {
      btnRaw.classList.toggle('raw-active', mode === 'raw');
      btnRaw.classList.remove('active');
    }

    if (mode === 'raw') {
      loadRawArticle();
    } else {
      dx_send("get_article", { id: el.currentId, raw: false, query: el.lastQuery || "" })
        .then(function (p) {
          el.vTitle.textContent = p.title || ("REF " + el.currentId);
          el.vMeta.textContent = "REF " + el.currentId + " · " + kb(p.raw_size) + " · " + (p.path || "");
          el.frame.srcdoc = p.html;
        });
    }
  }

  function loadRawArticle() {
    var key = el.currentId;
    if (_rawCache[key]) {
      renderRawContent(_rawCache[key]);
      return;
    }
    el.frame.srcdoc = '<body style="background:#16131b;color:#7c7884;display:flex;justify-content:center;align-items:center;height:100vh;font-family:sans-serif;">Carregando RAW…</body>';

    dx_send('get_article_raw', { id: el.currentId }).then(function (p) {
      _rawCache[key] = p;
      renderRawContent(p);
    }).catch(function (e) {
      el.frame.srcdoc = '<body style="background:#16131b;color:#ff6700;padding:40px;font-family:monospace;">Erro ao carregar RAW: ' + (e.message || e) + '</body>';
    });
  }

  function renderRawContent(p) {
    var content = p.content || '';
    var rawSize = p.raw_size || 0;
    var title = p.title || 'Sem título';
    var charCount = content.length;

    el.vMeta.innerHTML = '🔬 MODO RAW · ' + charCount.toLocaleString() + ' chars · ' +
      (rawSize / 1024).toFixed(1) + ' KB original';

    var escaped = content
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');

    var html = '<!DOCTYPE html><html><head><meta charset="UTF-8"><style>' +
      'body{background:#0f0d0f;color:#d2dce6;margin:0;padding:30px 40px;font-family:"Cascadia Code","Consolas",monospace;font-size:13px;line-height:1.6;}' +
      '.raw-header{background:#1a1a2e;border:1px solid #333;border-radius:8px;padding:16px 20px;margin-bottom:24px;}' +
      '.raw-header h1{color:#26bc5f;font-size:18px;margin:0 0 8px;font-family:"Segoe UI",sans-serif;}' +
      '.raw-header .stats{color:#7c7884;font-size:12px;}' +
      '.raw-header .stats span{color:#E38D53;font-weight:600;}' +
      'pre{white-space:pre-wrap;word-wrap:break-word;margin:0;color:#c4d0ae;}' +
      '</style></head><body>' +
      '<div class="raw-header">' +
      '<h1>🔬 ' + esc(title) + '</h1>' +
      '<div class="stats">Modo RAW — texto original completo sem processamento · ' +
      '<span>' + charCount.toLocaleString() + ' caracteres</span> · ' +
      '<span>' + (rawSize / 1024).toFixed(1) + ' KB</span>' +
      '</div></div>' +
      '<pre>' + escaped + '</pre>' +
      '</body></html>';

    el.frame.srcdoc = html;
  }

  function renderRelated(p) {
    if (!el.vRelated) {
      el.vRelated = document.createElement("div");
      el.vRelated.style.cssText = "display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;";
      el.vMeta.parentNode.insertBefore(el.vRelated, el.vMeta.nextSibling);
    }
    el.vRelated.innerHTML = "";
    var list = (p && p.related) || [];
    if (!list.length) return;
    var lab = document.createElement("span");
    lab.textContent = "Stub/redirect sem corpo — talvez:";
    lab.style.cssText = "font-size:12px;color:var(--text-muted);align-self:center;";
    el.vRelated.appendChild(lab);
    list.forEach(function (r) {
      var b = document.createElement("button");
      b.textContent = r.title;
      b.style.cssText = "padding:4px 10px;border-radius:14px;border:1px solid var(--border);background:var(--panel);color:var(--text-main);cursor:pointer;font-size:12px;";
      b.onclick = function () { openArticle(r.id, null); };
      el.vRelated.appendChild(b);
    });
  }

  function closeArticle() { el.viewer.hidden = true; el.frame.srcdoc = ""; }

  /* ── stats / toast ───────────────────────────────────────────────────── */
  function updateStats(s) {
    if (!s) return;
    $("#stat-count").textContent = (s.count || 0).toLocaleString("pt-BR") + " artigos";
    $("#stat-size").textContent = s.raw_mb ? s.raw_mb.toFixed(1) + " MB (raw)" : "—";
  }

  let toastT;
  function showToast(msg) {
    el.toast.textContent = msg; el.toast.hidden = false;
    requestAnimationFrame(function () { el.toast.classList.add("show"); });
    clearTimeout(toastT);
    toastT = setTimeout(function () {
      el.toast.classList.remove("show");
      setTimeout(function () { el.toast.hidden = true; }, 200);
    }, 3200);
  }

  /* ── sem resultados + sugestões ──────────────────────────────────────── */
  function showNoResultsWithSuggestions(query, suggestions) {
    el.empty.hidden = true;
    el.results.hidden = false;
    suggestions = suggestions || [];

    var html =
      '<section class="empty">' +
        '<div class="empty-glyph">🔍</div>' +
        '<h2>Nenhum resultado para "' + esc(query) + '"</h2>';

    if (suggestions.length) {
      html += '<p>Você quis dizer:</p><div class="suggests">';
      for (var i = 0; i < suggestions.length; i++) {
        html += '<button class="suggest suggestion-chip" data-q="' + esc(suggestions[i]) + '">' +
                esc(suggestions[i]) + '</button>';
      }
      html += '</div>';
    } else {
      html += '<p>Tente outros termos ou verifique a ortografia.</p>';
    }
    html += '</section>';

    el.results.innerHTML = html;

    var chips = el.results.querySelectorAll(".suggestion-chip");
    for (var i = 0; i < chips.length; i++) {
      chips[i].addEventListener("click", function () {
        document.getElementById("search").value = this.dataset.q;
        ThothSearch.run(this.dataset.q);
      });
    }
    _reveal();
  }

  /* ── init ────────────────────────────────────────────────────────────── */
  function init() {
    el.content = $("#content"); el.results = $("#results"); el.empty = $("#empty");
    el.title = $("#results-title"); el.count = $("#results-count");
    el.switch = $("#view-switch"); el.viewer = $("#viewer"); el.frame = $("#viewer-frame");
    el.vTitle = $("#viewer-title"); el.vMeta = $("#viewer-meta"); el.toast = $("#toast");

    if (typeof window.__dx_send__ !== "function") installMock();

    $("#view-switch").addEventListener("click", function (e) {
      const b = e.target.closest(".view-btn"); if (b) setView(b.dataset.view);
    });
    document.querySelectorAll(".filter-chip").forEach(function (c) {
      c.addEventListener("click", function () {
        document.querySelectorAll(".filter-chip").forEach(function (x) { x.classList.remove("active"); });
        c.classList.add("active");
      });
    });
    document.querySelectorAll(".nav-item[data-nav]").forEach(function (n) {
      n.addEventListener("click", function () {
        document.querySelectorAll(".nav-item[data-nav]").forEach(function (x) { x.classList.remove("active"); });
        n.classList.add("active");
        if (n.dataset.nav === "search") $("#search").focus();
        if (n.dataset.nav === "home") { $("#search").value = ""; showEmpty(); setTitle("Acervo", ""); }
      });
    });
    document.querySelectorAll(".suggest").forEach(function (s) {
      s.addEventListener("click", function () { $("#search").value = s.dataset.q; ThothSearch.run(s.dataset.q); });
    });
    el.results.addEventListener("click", function (e) {
      const c = e.target.closest(".card"); if (c) openArticle(c.dataset.id, c);
    });
    el.viewer.addEventListener("click", function (e) { if (e.target.hasAttribute("data-close")) closeArticle(); });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !el.viewer.hidden) closeArticle();
      if (e.key === "/" && document.activeElement !== $("#search")) { e.preventDefault(); $("#search").focus(); }
    });

    /* Botões de modo RAW / Limpo */
    var btnClean = document.getElementById('btn-mode-clean');
    var btnRaw = document.getElementById('btn-mode-raw');
    if (btnClean) btnClean.addEventListener('click', function () { switchViewerMode('clean'); });
    if (btnRaw) btnRaw.addEventListener('click', function () { switchViewerMode('raw'); });

    let saved = "grid";
    try { saved = localStorage.getItem("thoth_view") || "grid"; } catch (e) {}
    setView(saved);
    showEmpty();
    dx_send("stats").then(updateStats).catch(function () {});
  }

  return {
    init: init, setView: setView, renderResults: renderResults, showSkeleton: showSkeleton,
    showEmpty: showEmpty, setTitle: setTitle, openArticle: openArticle, closeArticle: closeArticle,
    updateStats: updateStats, showToast: showToast,
    showNoResultsWithSuggestions: showNoResultsWithSuggestions
  };
})();