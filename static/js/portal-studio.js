(() => {
  const assetUrl = document.currentScript.src;
  const root = document.documentElement;
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const guide = document.querySelector("[data-studio-guide]");
  const loads = new Map();
  const fa = () => root.lang === "fa";
  const messages = (persian, english) => (fa() ? persian : english);

  function load(name, globalName) {
    if (window[globalName]) return Promise.resolve(window[globalName]);
    if (loads.has(name)) return loads.get(name);

    const pending = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = new URL(`../vendor/portal-studio/${name}.min.js`, assetUrl);
      script.onload = () => window[globalName]
        ? resolve(window[globalName])
        : reject(new Error(`Missing library: ${name}`));
      script.onerror = reject;
      document.head.append(script);
    }).catch((error) => {
      loads.delete(name);
      throw error;
    });
    loads.set(name, pending);
    return pending;
  }

  function attachGuide() {
    const syncNavigation = (container) => {
      document.title = container.dataset.guideTitle;
      guide.querySelector("[data-guide-language]").href = container.dataset.guideLanguageHref;
      for (const link of guide.querySelectorAll("nav a")) {
        if (link.dataset.guideTopic === container.dataset.guideTopic) {
          link.setAttribute("aria-current", "page");
        } else {
          link.removeAttribute("aria-current");
        }
      }
    };

    load("barba", "barba").then((barba) => {
      let gsap;
      if (!reducedMotion.matches) {
        load("gsap", "gsap").then((library) => { gsap = library; }).catch(() => {});
      }
      barba.init({
        timeout: 5000,
        preventRunning: true,
        prevent: ({ el, href }) => {
          const next = new URL(href, location.href);
          return !el.matches("[data-guide-topic]") || next.pathname === location.pathname ||
            next.search !== location.search;
        },
        transitions: [{
          name: "guide",
          beforeLeave({ current }) {
            current.container.setAttribute("inert", "");
          },
          leave({ current }) {
            if (!gsap || reducedMotion.matches) return;
            return gsap.to(current.container, { opacity: 0, duration: 0.12 });
          },
          beforeEnter({ next }) {
            syncNavigation(next.container);
            window.scrollTo(0, 0);
          },
          enter({ next }) {
            if (!gsap || reducedMotion.matches) return;
            return gsap.from(next.container, {
              opacity: 0.25, y: 8, duration: 0.25, ease: "power1.out",
              clearProps: "opacity,transform",
            });
          },
          after({ next }) {
            next.container.querySelector("h1")?.focus({ preventScroll: true });
          },
        }],
      });
    }).catch(() => {});
  }

  if (guide) {
    attachGuide();
    return;
  }

  const isStudio = () => root.dataset.portalSkin === "studio";
  const metrics = document.querySelector("#nx-dashboard .nx-metrics, #dealer-dashboard .dealer-metrics");
  const mainTitle = document.querySelector("#nx-dashboard .portal-welcome h1, .portal-reseller-workspace .intro h1");
  let lenis;
  let appearanceRun;
  let lastMotionState;
  let arranger;
  let activeHero;

  function syncMotion() {
    const allowed = isStudio() && !reducedMotion.matches;
    if (allowed === lastMotionState) return;
    lastMotionState = allowed;
    lenis?.destroy();
    lenis = undefined;
    activeHero?.revert();
    activeHero = undefined;
    const run = Symbol();
    appearanceRun = run;
    if (!allowed) return;

    load("lenis", "Lenis").then((Lenis) => {
      if (run !== appearanceRun) return;
      lenis = new Lenis({
        autoRaf: true,
        duration: 0.45,
        syncTouch: false,
        prevent: (node) => Boolean(node.closest?.(
          ".sidebar, .nx-mobile-nav, dialog, [role='dialog'], .table-responsive, textarea"
        )),
      });
    }).catch(() => {});

    if (mainTitle?.getClientRects().length) {
      load("gsap", "gsap").then((gsap) => {
        if (run !== appearanceRun) return;
        activeHero = gsap.from(mainTitle, {
          y: 9, opacity: 0.65, duration: 0.34, ease: "power2.out",
          clearProps: "opacity,transform",
        });
      }).catch(() => {});
    }
  }

  function registerArranger(container) {
    const cards = [...container.children].filter((card) => card.querySelector("strong[id]"));
    if (cards.length < 2) return;
    const identifiers = new Map(cards.map((card) => [card.querySelector("strong[id]").id, card]));
    const section = container.closest("[id]").id;
    const key = `wgportal-studio-order-${section}`;
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "studio-arrange";
    toggle.setAttribute("aria-pressed", "false");
    toggle.hidden = true;
    container.before(toggle);

    let grid;
    let observer;
    let opening = false;
    let dimensions;
    let originalWidth;

    const labeledButtons = {
      prev: ["جابه‌جایی به موقعیت قبلی", "Move to previous position", "−"],
      next: ["جابه‌جایی به موقعیت بعدی", "Move to next position", "+"],
      drag: ["دستگیرهٔ جابه‌جایی", "Drag handle", "⠿"],
    };

    const controls = new Map(cards.map((card) => {
      const wrapper = document.createElement("div");
      wrapper.className = "studio-card-controls";
      wrapper.hidden = true;
      for (const [direction, options] of Object.entries(labeledButtons)) {
        const control = document.createElement("button");
        control.type = "button";
        control.dataset.studioCardMove = direction;
        control.textContent = options[2];
        if (direction === "drag") {
          control.dataset.studioHandle = "";
          control.tabIndex = -1;
        }
        wrapper.append(control);
      }
      card.append(wrapper);
      return [card, wrapper];
    }));

    function syncLabels() {
      const expanded = !!grid;
      toggle.textContent = expanded
        ? messages("پایان مرتب‌سازی", "Finish arranging")
        : messages("مرتب‌سازی کارت‌ها", "Arrange cards");
      toggle.setAttribute("aria-pressed", String(expanded));
      const current = grid?.getItems().map((item) => item.getElement()) ?? cards;
      for (const [card, wrapper] of controls) {
        const title = card.querySelector("span:not([class])")?.textContent.trim();
        const index = current.indexOf(card);
        for (const control of wrapper.children) {
          const direction = control.dataset.studioCardMove;
          const label = messages(...labeledButtons[direction]);
          control.title = label;
          control.setAttribute("aria-label", title ? `${label} · ${title}` : label);
          if (direction === "prev" || direction === "next") {
            const edge = direction === "prev" ? 0 : current.length - 1;
            control.setAttribute("aria-disabled", String(index === edge));
          }
        }
      }
    }

    function applyOrder(saved) {
      const ordered = [...new Set(saved)].map((id) => identifiers.get(id)).filter(Boolean);
      container.append(...ordered, ...cards.filter((card) => !ordered.includes(card)));
    }

    function saveOrder() {
      try {
        const current = grid.getItems().map((item) => item.getElement().querySelector("strong[id]").id);
        localStorage.setItem(key, JSON.stringify(current));
      } catch {
        // The current layout still works when storage is disabled.
      }
    }

    function measure() {
      container.classList.remove("studio-muuri");
      const style = getComputedStyle(container);
      const columns = style.gridTemplateColumns.trim().split(/\s+/).length;
      const gapX = parseFloat(style.columnGap) || 0;
      const gapY = parseFloat(style.rowGap) || 0;
      const width = (container.clientWidth - gapX * (columns - 1)) / columns;
      dimensions = { columns, gapX, gapY, width };
      originalWidth = container.clientWidth;
      container.style.setProperty("--studio-item-width", `${width}px`);
      container.classList.add("studio-muuri");
    }

    function layout(_grid, id, items, width, _height, done) {
      const { columns, gapX, gapY, width: itemWidth } = dimensions;
      const rtl = root.dir === "rtl";
      const slots = [];
      let y = 0;
      let tallest = 0;
      items.forEach((item, index) => {
        const column = index % columns;
        const x = column * (itemWidth + gapX);
        slots.push(rtl ? width - itemWidth - x : x, y);
        tallest = Math.max(tallest, item.getHeight());
        if (column === columns - 1 && index < items.length - 1) {
          y += tallest + gapY;
          tallest = 0;
        }
      });
      done({ id, items, slots, styles: { height: `${y + tallest}px` } });
    }

    function stop(restore = false) {
      observer?.disconnect();
      observer = undefined;
      if (grid) {
        grid.synchronize();
        saveOrder();
        grid.destroy();
        grid = undefined;
      }
      container.classList.remove("studio-muuri");
      container.style.removeProperty("--studio-item-width");
      for (const wrapper of controls.values()) wrapper.hidden = true;
      if (restore) applyOrder([]);
      syncLabels();
    }

    async function start() {
      if (opening) return;
      opening = true;
      try {
        const Muuri = await load("muuri", "Muuri");
        if (!isStudio() || !container.clientWidth) return;
        for (const wrapper of controls.values()) wrapper.hidden = false;
        measure();
        grid = new Muuri(container, {
          items: [...container.children].filter((card) => controls.has(card)),
          layout,
          layoutDuration: reducedMotion.matches ? 0 : 210,
          dragRelease: { duration: reducedMotion.matches ? 0 : 210 },
          dragEnabled: true,
          dragHandle: "[data-studio-handle]",
          itemClass: "studio-muuri-item",
          itemDraggingClass: "studio-item-dragging",
          layoutOnResize: false,
        });
        grid.on("dragReleaseEnd", () => {
          grid.synchronize();
          saveOrder();
          syncLabels();
        });
        observer = new ResizeObserver(() => {
          if (!grid || !container.clientWidth || container.clientWidth === originalWidth) return;
          measure();
          grid.refreshItems().layout(true);
        });
        observer.observe(container);
        syncLabels();
      } catch {
        stop();
      } finally {
        opening = false;
      }
    }

    toggle.addEventListener("click", () => grid ? stop() : start());
    container.addEventListener("click", (event) => {
      const button = event.target.closest("[data-studio-card-move]");
      if (!grid || !button || button.dataset.studioHandle !== undefined ||
        button.getAttribute("aria-disabled") === "true") return;
      const card = button.closest(".studio-muuri-item");
      const items = grid.getItems();
      const position = items.findIndex((item) => item.getElement() === card);
      const destination = position + (button.dataset.studioCardMove === "prev" ? -1 : 1);
      if (position < 0 || !items[destination]) return;
      grid.move(items[position], items[destination]);
      grid.synchronize();
      saveOrder();
      syncLabels();
      button.focus({ preventScroll: true });
    });

    return (reapplyOrder = false) => {
      toggle.hidden = !isStudio();
      if (!isStudio()) {
        stop(true);
      } else {
        if (reapplyOrder && !grid) {
          try {
            const saved = JSON.parse(localStorage.getItem(key));
            if (Array.isArray(saved)) applyOrder(saved);
          } catch {
            // A malformed saved order is treated as the default order.
          }
        }
        syncLabels();
        if (grid) grid.layout(true);
      }
    };
  }

  const desk = metrics?.closest("#nx-dashboard, #dealer-dashboard");
  let deskToolbar;

  function syncDesk() {
    if (!desk) return;
    if (!isStudio()) {
      delete desk.dataset.studioView;
      if (deskToolbar) deskToolbar.hidden = true;
      return;
    }
    if (!deskToolbar) {
      deskToolbar = document.createElement("div");
      deskToolbar.className = "studio-desk-toolbar";
      const group = document.createElement("div");
      group.className = "studio-desk-views";
      group.setAttribute("role", "group");
      const views = [
        ["overview", "فعالیت شبکه", "Network activity", "fa-wave-square"],
        ["network", "اتصال‌ها", "Connections", "fa-diagram-project"],
        ["operations", "عملیات", "Operations", "fa-sliders"],
      ];
      for (const [key, persian, english, icon] of views) {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.studioViewChoice = key;
        const graphic = document.createElement("i");
        graphic.className = "fas " + icon;
        graphic.setAttribute("aria-hidden", "true");
        const label = document.createElement("span");
        label.dataset.fa = persian;
        label.dataset.en = english;
        button.append(graphic, label);
        group.append(button);
      }
      deskToolbar.append(group);
      const anchor = desk.querySelector(".portal-welcome, .section-head");
      anchor.after(deskToolbar);
      const arrange = desk.querySelector(".studio-arrange");
      if (arrange) deskToolbar.append(arrange);
      group.addEventListener("click", (event) => {
        const button = event.target.closest("[data-studio-view-choice]");
        if (!button) return;
        if (button.dataset.studioViewChoice !== "overview") {
          deskToolbar.querySelector(".studio-arrange[aria-pressed=true]")?.click();
        }
        desk.dataset.studioView = button.dataset.studioViewChoice;
        syncDesk();
      });
    }
    deskToolbar.hidden = false;
    desk.dataset.studioView ||= "overview";
    const group = deskToolbar.querySelector("[role=group]");
    group.setAttribute("aria-label", messages("نمای داشبورد", "Dashboard view"));
    for (const button of group.children) {
      const label = button.lastElementChild;
      const value = messages(label.dataset.fa, label.dataset.en);
      if (label.textContent !== value) label.textContent = value;
      button.setAttribute("aria-pressed", String(button.dataset.studioViewChoice === desk.dataset.studioView));
    }
  }

  function syncStudio(reapplyOrder = false) {
    if (metrics && !arranger && isStudio()) arranger = registerArranger(metrics);
    arranger?.(reapplyOrder);
    syncDesk();
    syncMotion();
  }

  syncStudio(true);
  window.addEventListener("wg-design-change", () => syncStudio(true));
  reducedMotion.addEventListener("change", () => {
    if (arranger) {
      const active = document.querySelector(".studio-arrange[aria-pressed='true']");
      if (active) active.click();
    }
    syncStudio();
  });
  new MutationObserver(() => syncStudio()).observe(root, {
    attributes: true,
    attributeFilter: ["lang", "dir"],
  });
})();
