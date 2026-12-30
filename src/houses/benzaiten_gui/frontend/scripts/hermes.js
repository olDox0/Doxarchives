/* scripts/hermes.js — ponte pura JS <-> Python (camada 1)
 * Se o canal nativo (__dx_send__) existir, fala com o Python.
 * Senão (preview no browser), delega a window.__mock_handler__ com
 * latência simulada, só para o skeleton shimmer respirar.
 * O código de busca é idêntico nos dois modos: sempre `await dx_send(...)`. */
(function () {
  const pending = {};
  let counter = 0;

  // chamado pelo Python via eval_js: window.__dx_receive__(json)
  window.__dx_receive__ = function (jsonStr) {
    let r;
    try { r = JSON.parse(jsonStr); }
    catch (e) { console.error("[hermes] parse:", e); return; }
    const cb = pending[r.id];
    if (!cb) return;
    delete pending[r.id];
    r.status === "success" ? cb.resolve(r.payload) : cb.reject(r.payload || {});
  };

  window.dx_send = function (action, payload) {
    return new Promise(function (resolve, reject) {
      if (typeof window.__dx_send__ === "function") {
        const id = "r" + (++counter);
        pending[id] = { resolve: resolve, reject: reject };
        window.__dx_send__(JSON.stringify({ id: id, action: action, payload: payload || {} }));
      } else if (typeof window.__mock_handler__ === "function") {
        // modo offline/preview
        setTimeout(function () {
          try { resolve(window.__mock_handler__(action, payload || {})); }
          catch (e) { reject({ error: String(e) }); }
        }, 220);
      } else {
        reject({ error: "no bridge and no mock" });
      }
    });
  };
})();