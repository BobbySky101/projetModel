// Forwards a page from content.js to metro_prices.py on 127.0.0.1, then closes the tab.
// If the script does not accept it, the tab stays open so you can see what happened.
chrome.runtime.onMessage.addListener((msg, sender) => {
  if (!sender.tab || !/^\d{2,5}$/.test(String(msg.port))) return;
  fetch(`http://127.0.0.1:${msg.port}/page`, {
    method: "POST",
    headers: { "Content-Type": "text/plain" },
    body: JSON.stringify(msg),
  })
    .then((r) => { if (r.ok) chrome.tabs.remove(sender.tab.id); })
    .catch(() => {});
});
