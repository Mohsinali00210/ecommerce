/* Shan Zee analytics: time on page / product, variant views and product clicks.
   Sends small JSON batches with navigator.sendBeacon to /a/collect/ (same site, first-party).
   No third-party trackers, no fingerprinting. Respects Do Not Track / Global Privacy Control. */
(function () {
  "use strict";
  if (window.szAnalytics) return;
  var meta = document.querySelector('meta[name="sz-pv"]');
  var pv = meta ? meta.content : "";
  var dnt = navigator.doNotTrack === "1" || window.doNotTrack === "1" || navigator.globalPrivacyControl === true;
  var URL_ = "/a/collect/";
  var queue = [];
  var visibleMs = 0, since = document.visibilityState === "visible" ? Date.now() : 0;
  var sentLeave = false;
  var productEl = document.querySelector("[data-sz-product]");
  var productId = productEl ? productEl.getAttribute("data-sz-product") : "";
  var variantId = productEl ? (productEl.getAttribute("data-sz-variant") || "") : "";
  var seenVariants = {};
  var sentProductS = 0;           // product time already reported (deltas only, never double counted)

  function flush() {
    if (!queue.length || dnt) { queue = []; return; }
    var body = JSON.stringify({ e: queue.splice(0, 20) });
    try {
      if (navigator.sendBeacon && navigator.sendBeacon(URL_, new Blob([body], { type: "application/json" }))) return;
    } catch (e) { /* fall through */ }
    try { fetch(URL_, { method: "POST", body: body, keepalive: true, credentials: "same-origin",
                        headers: { "Content-Type": "application/json" } }); } catch (e) { /* ignore */ }
  }
  function push(ev) { queue.push(ev); if (queue.length >= 10) flush(); }
  function seconds() {
    var ms = visibleMs + (since ? Date.now() - since : 0);
    return Math.round(ms / 1000);
  }
  function leave() {
    if (sentLeave) return;
    sentLeave = true;
    var s = seconds();
    if (pv) push({ t: "leave", pv: pv, s: s, title: document.title.slice(0, 200) });
    if (productId && s > sentProductS) { push({ t: "time", p: productId, v: variantId, s: s - sentProductS }); sentProductS = s; }
    flush();
  }

  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "hidden") {
      if (since) { visibleMs += Date.now() - since; since = 0; }
      leave();
    } else {
      since = Date.now();
      sentLeave = false;          // came back: the next hide sends the updated total
    }
  });
  window.addEventListener("pagehide", leave);

  // Clicks on product links in listings (home, search, categories, related products)
  document.addEventListener("click", function (e) {
    var a = e.target.closest ? e.target.closest('a[href*="/product/"]') : null;
    if (!a) return;
    var m = a.getAttribute("href").match(/\/product\/([^\/?#]+)\/?/);
    if (m && m[1] !== "undefined" && !/quick-view/.test(a.getAttribute("href"))) push({ t: "click", slug: decodeURIComponent(m[1]) });
  }, true);

  window.szAnalytics = {
    variant: function (pid, vid) {
      if (!pid || !vid) return;
      productId = String(pid); variantId = String(vid);
      if (seenVariants[vid]) return;
      seenVariants[vid] = 1;
      push({ t: "variant", p: pid, v: vid });
      setTimeout(flush, 1500);
    },
    flush: flush
  };
})();
