// Runs on metro.ca search and flyer pages. Acts only when the URL fragment carries the
// marker added by metro_prices.py (#metro-prices&port=..&id=..&token=..).
// The fragment is never sent to Metro's server.
(() => {
  const PREFIX = "#metro-prices&";
  if (!location.hash.startsWith(PREFIX)) return;
  const params = new URLSearchParams(location.hash.slice(PREFIX.length));
  const port = params.get("port");
  const id = params.get("id");
  const token = params.get("token");
  if (!/^\d{2,5}$/.test(port || "") || !id || !token) return;

  // Drop the token from the address bar and history.
  history.replaceState(null, "", location.pathname + location.search);

  const started = Date.now();
  const send = (msg) => chrome.runtime.sendMessage({ port, id, token, url: location.href, ...msg });

  const tick = () => {
    const tiles = document.querySelectorAll(".default-product-tile");
    if (tiles.length) {
      // Only the store name and the product tiles: no scripts, cookies or account data.
      const store = document.createElement("span");
      store.className = "cartStoreInfo";
      store.textContent = (document.querySelector(".cartStoreInfo")?.textContent || "").trim();
      const html = "<!doctype html><meta charset=\"utf-8\"><body>" + store.outerHTML +
        Array.from(tiles, (t) => t.outerHTML).join("\n") + "</body>";
      send({ status: "ok", html });
    } else if (Date.now() - started > 15000) {
      send({ status: "no-tiles", title: document.title, text: (document.body?.innerText || "").slice(0, 2000) });
    } else {
      setTimeout(tick, 500);
    }
  };
  tick();
})();
