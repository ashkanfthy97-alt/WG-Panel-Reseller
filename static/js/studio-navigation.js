(() => {
  const routes = {
    "/users": ["css/users.css", "css/users-page.css", "css/peer-workspace.css", "js/users.js"],
    "/nodes": ["css/nodes.css", "js/nodes.js"],
    "/subscriptions": ["css/subscriptions.css", "css/subscription-dark.css"],
    "/settings": ["css/settings.css", "css/settings-dark.css", "js/settings.js"],
    "/logs": ["css/logs.css", "css/logs-dark.css", "js/logs.js"],
    "/backup": ["css/backup.css", "css/backup-dark.css"],
    "/operations": ["css/operations.css", "js/operations.js"],
  };
  const source = new URL(document.currentScript.src);
  const revision = source.searchParams.get("rev");
  const warmed = new Set();
  function warm(event) {
    if (document.documentElement.dataset.portalSkin !== "studio" || navigator.connection?.saveData) return;
    const anchor = event.target.closest?.("#panel-sidebar a[href], .nx-mobile-nav a[href], .ws-shortcuts a[href]");
    if (!anchor || anchor.origin !== location.origin) return;
    for (const file of routes[anchor.pathname] || []) {
      if (warmed.has(file)) continue;
      warmed.add(file);
      const url = new URL("../" + file, source);
      if (revision) url.searchParams.set("rev", revision);
      const link = document.createElement("link");
      link.rel = "prefetch";
      link.href = url.href;
      document.head.append(link);
    }
  }
  for (const event of ["focusin", "pointerover", "touchstart"]) {
    document.addEventListener(event, warm, { passive: true });
  }
})();
