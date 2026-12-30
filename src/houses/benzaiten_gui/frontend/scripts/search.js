/* scripts/search.js — busca por ENTER + sugestões vivas + fallback inteligente */
window.ThothSearch = (function () {

  const SUGGESTIONS = [
    "oxidation", "oxide", "iron oxide", "chemical compound",
    "catalysis", "polymer", "nanoparticle", "crystallography",
    "spectroscopy", "chromatography", "electrochemistry",
    "thermodynamics", "quantum chemistry", "molecular orbital"
  ];

  function init() {
    const input = document.getElementById("search");

    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        const q = input.value.trim();
        if (q) run(q);
      }
    });

    input.addEventListener("input", function () {
      if (!this.value.trim()) {
        ThothUI.showEmpty();
        ThothUI.setTitle("Acervo", "");
      }
    });

    loadDynamicSuggestions();
  }

  /* Sugestões vivas: o Hades serve títulos reais do banco carregado.
     Se a ponte falhar (preview offline), as estáticas permanecem. */
  function loadDynamicSuggestions() {
    var box = document.getElementById("suggests");
    if (!box) return;

    dx_send("suggest", { n: 8 }).then(function (p) {
      var list = (p && p.suggestions) || [];
      if (!list.length) return;
      box.innerHTML = "";
      list.forEach(function (t) {
        var b = document.createElement("button");
        b.className = "suggest";
        b.setAttribute("data-q", t);
        b.textContent = t;
        box.appendChild(b);
      });
    }).catch(function () { /* preview offline: mantém estáticas */ });

    box.addEventListener("click", function (e) {
      var b = e.target.closest ? e.target.closest(".suggest") : null;
      if (!b) return;
      e.stopPropagation();
      var q = b.getAttribute("data-q") || "";
      if (!q) return;
      document.getElementById("search").value = q;
      run(q);
    });
  }

  function run(q) {
    if (!q) {
      ThothUI.showEmpty();
      ThothUI.setTitle("Acervo", "");
      return;
    }

    ThothUI.setTitle("Buscando", "…");
    ThothUI.showSkeleton();

    dx_send("search", { query: q, limit: 20 }).then(function (p) {
      if (p.notice) ThothUI.showToast(p.notice);
      const results = p.results || [];

      if (results.length === 0) {
        ThothUI.showNoResultsWithSuggestions(q, p.suggestions || []);
        ThothUI.setTitle('Nenhum resultado para "' + q + '"', "");
      } else {
        ThothUI.renderResults(results, q);
        ThothUI.setTitle('Resultados para "' + q + '"', "· " + results.length);
      }
      document.getElementById("stat-page").textContent = results.length + " resultado(s)";
    }).catch(function () {
      ThothUI.showNoResultsWithSuggestions(q, []);
      ThothUI.showToast("Falha na busca.");
    });
  }

  return { init: init, run: run };
})();