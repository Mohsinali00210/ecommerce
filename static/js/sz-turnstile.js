/* Cloudflare Turnstile helper (see adminpanel/spam.py).
 * - Renders every <div class="sz-turnstile" data-sitekey=".."> (lazily: modals / hidden blocks when shown).
 * - Classic <form> posts carry the token as the hidden "cf-turnstile-response" field (added by Cloudflare).
 * - fetch()/XHR POSTs to a widget's data-endpoint get its token in the X-Turnstile-Token header; the
 *   widget is reset afterwards because tokens are single-use. Other requests are left alone.
 */
(function () {
  if (window.SZTurnstile) return;
  var widgets = [];           // {el, id}

  var API = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=szTurnstileReady";
  var loading = false;
  function ensureApi() {
    if (window.turnstile || loading) return;
    loading = true;
    var sc = document.createElement("script");
    sc.src = API; sc.async = true; sc.defer = true;
    document.head.appendChild(sc);
  }

  // Widgets inside a modal (sign-up) or a hidden block wait until shown (call SZTurnstile.render()),
  // so normal pages don't load Cloudflare at all.
  function pending(scope) {
    return Array.prototype.filter.call((scope || document).querySelectorAll(".sz-turnstile:not([data-rendered])"),
      function (el) { return !el.closest("[hidden]") && (!el.closest(".modal") || el.closest(".modal.show")); });
  }

  function renderAll() {
    if (!pending().length) return;
    if (!window.turnstile) return ensureApi();
    pending().forEach(function (el) {
      el.setAttribute("data-rendered", "1");
      var id = window.turnstile.render(el, {
        sitekey: el.getAttribute("data-sitekey"),
        action: el.getAttribute("data-action") || undefined,
        theme: document.documentElement.getAttribute("data-bs-theme") === "dark" ? "dark" : "light",
        "refresh-expired": "auto",
      });
      widgets.push({ el: el, id: id });
    });
  }
  window.szTurnstileReady = renderAll;

  function pathOf(url) {
    try { return new URL(url, location.href).pathname; } catch (e) { return ""; }
  }

  function pick(url) {
    var path = pathOf(url);
    for (var i = 0; i < widgets.length; i++) {
      var ep = widgets[i].el.getAttribute("data-endpoint");
      if (ep && path === ep) return widgets[i];
    }
    return null;
  }

  function token(url) {
    var w = pick(url);
    if (!w || !window.turnstile) return "";
    try { return window.turnstile.getResponse(w.id) || ""; } catch (e) { return ""; }
  }

  function reset(url) {
    var w = pick(url);
    if (w && window.turnstile) { try { window.turnstile.reset(w.id); } catch (e) {} }
  }

  function sameOrigin(url) {
    try { return new URL(url, location.href).origin === location.origin; } catch (e) { return false; }
  }

  if (window.fetch) {
    var orig = window.fetch;
    window.fetch = function (input, init) {
      var method = ((init && init.method) || (input && input.method) || "GET").toUpperCase();
      var url = typeof input === "string" ? input : (input && input.url) || "";
      var t = method !== "GET" && sameOrigin(url) ? token(url) : "";
      if (t) {
        init = init || {};
        var h = new Headers(init.headers || (typeof input !== "string" && input.headers) || {});
        h.set("X-Turnstile-Token", t);
        init.headers = h;
      }
      var p = orig.call(this, input, init);
      if (t) { var r = function () { reset(url); }; p.then(r, r); }
      return p;
    };
  }
  var send = XMLHttpRequest.prototype.send, open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (m, u) { this._szM = m; this._szU = u; return open.apply(this, arguments); };
  XMLHttpRequest.prototype.send = function () {
    if ((this._szM || "GET").toUpperCase() !== "GET" && sameOrigin(this._szU)) {
      var u = this._szU, t = token(u);
      if (t) { this.setRequestHeader("X-Turnstile-Token", t); this.addEventListener("loadend", function () { reset(u); }); }
    }
    return send.apply(this, arguments);
  };

  window.SZTurnstile = { token: token, reset: reset, render: renderAll };   // token(url) / reset(url)
  document.addEventListener("shown.bs.modal", renderAll);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", renderAll);
  else renderAll();
})();
