(() => {
  "use strict";
  const root = document.documentElement;
  const dialog = document.getElementById("studio-palette");
  if (!dialog) return;

  const storageKey = "wgportal-studio-colors-v1";
  const presets = {
    dark: {
      iris: { canvas: "#101426", accent: "#b9b0ff" },
      ocean: { canvas: "#0c1d2c", accent: "#66d6ed" },
      rose: { canvas: "#231725", accent: "#f5a7c5" },
    },
    light: {
      iris: { canvas: "#f3f3fc", accent: "#6151b8" },
      ocean: { canvas: "#ebf6f9", accent: "#08657e" },
      rose: { canvas: "#fff2f6", accent: "#a13663" },
    },
  };
  const fields = Object.fromEntries(["canvas", "accent"].map(key => [key, {
    color: document.getElementById(`studio-${key}-color`),
    hex: document.getElementById(`studio-${key}-hex`),
  }]));
  const valid = value => typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value);
  const light = "#ffffff";
  const dark = "#000000";

  function read() {
    try {
      const result = {};
      const stored = JSON.parse(localStorage.getItem(storageKey));
      for (const mode of ["light", "dark"]) {
        if (valid(stored?.[mode]?.accent) && valid(stored[mode].canvas)) {
          result[mode] = { accent: stored[mode].accent.toLowerCase(), canvas: stored[mode].canvas.toLowerCase() };
        }
      }
      return result;
    } catch { return {}; }
  }

  const rgb = hex => hex.slice(1).match(/../g).map(channel => parseInt(channel, 16));
  function mix(a, b, t) {
    const target = rgb(b);
    return "#" + rgb(a).map((v, i) =>
      Math.round(v * (1 - t) + target[i] * t).toString(16).padStart(2, "0")).join("");
  }
  function luminance(color) {
    const [r, g, b] = rgb(color).map(channel => {
      const c = channel / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }
  function contrast(a, b) {
    const x = luminance(a), y = luminance(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  }
  const ink = color => contrast(light, color) >= contrast(dark, color) ? light : dark;
  function legible(color, target, backgrounds) {
    for (let step = 0; step < 20; step++) {
      const candidate = mix(color, target, step / 20);
      if (backgrounds.every(bg => contrast(candidate, bg) >= 4.5)) return candidate;
    }
    return target;
  }
  function tokens({ canvas, accent }) {
    const text = ink(canvas);
    const surface = amount => {
      const preferred = mix(canvas, light, amount);
      return contrast(preferred, text) >= 4.5 ? preferred : mix(canvas, dark, amount);
    };
    const rail = surface(0.025), panel = surface(0.05), raised = surface(0.09);
    const tintBase = mix(canvas, accent, 0.15);
    const tint = contrast(tintBase, text) >= 4.5 ? tintBase : panel;
    const field = surface(0.015);
    const layers = [canvas, rail, panel, raised, field, tint];
    return {
      canvas, accent, rail, panel, raised, field, tint, text: legible(mix(canvas, text, 0.93), text, layers),
      muted: legible(mix(canvas, text, 0.65), text, layers),
      line: mix(panel, text, 0.23), ink: ink(accent),
      "accent-text": legible(accent, text, layers),
      scheme: text === dark ? "light" : "dark",
    };
  }

  let saved = read();
  let activeMode;
  let opener;
  const tokenNames = Object.keys(tokens(presets.dark.iris));
  const themeMode = () => root.dataset.theme === "light" ? "light" : "dark";
  function refresh() {
    const studio = root.dataset.portalSkin === "studio";
    if (!studio) {
      if (dialog.open) dialog.close();
      if (activeMode) tokenNames.forEach(name => root.style.removeProperty("--studio-" + name));
      activeMode = undefined;
      return;
    }
    activeMode = themeMode();
    const selected = saved[activeMode] || presets[activeMode].iris;
    for (const [name, value] of Object.entries(tokens(selected))) {
      root.style.setProperty("--studio-" + name, value);
    }
    for (const [key, inputs] of Object.entries(fields)) {
      inputs.color.value = selected[key];
      inputs.hex.value = selected[key];
      inputs.hex.removeAttribute("aria-invalid");
    }
    for (const button of dialog.querySelectorAll("[data-studio-preset]")) {
      const preset = presets[activeMode][button.dataset.studioPreset];
      button.setAttribute("aria-pressed", String(preset.canvas === selected.canvas && preset.accent === selected.accent));
    }
  }
  function change(next) {
    if (!activeMode) return;
    if (next) saved[activeMode] = next;
    else delete saved[activeMode];
    try { localStorage.setItem(storageKey, JSON.stringify(saved)); } catch { /* Keep the current tab usable. */ }
    refresh();
  }
  function updateField(key, value) {
    const hex = value.startsWith("#") ? value : "#" + value;
    if (!valid(hex)) {
      fields[key].hex.setAttribute("aria-invalid", "true");
      return;
    }
    change({ ...(saved[activeMode] || presets[activeMode].iris), [key]: hex.toLowerCase() });
  }
  for (const [key, controls] of Object.entries(fields)) {
    controls.hex.addEventListener("input", () => updateField(key, controls.hex.value));
    controls.color.addEventListener("input", () => updateField(key, controls.color.value));
  }
  dialog.querySelectorAll("[data-studio-preset]").forEach(button => {
    button.addEventListener("click", () => change({ ...presets[activeMode][button.dataset.studioPreset] }));
  });
  dialog.querySelector("[data-studio-reset]").addEventListener("click", () => change(null));
  document.querySelectorAll("[data-studio-palette-open]").forEach(button => {
    button.addEventListener("click", () => {
      if (root.dataset.portalSkin !== "studio" || dialog.open) return;
      opener = button;
      refresh();
      dialog.showModal();
      dialog.querySelector(".studio-palette-close").focus();
    });
  });
  dialog.addEventListener("close", () => {
    if (opener?.isConnected && opener.getClientRects().length) opener.focus({ preventScroll: true });
  });
  window.addEventListener("storage", event => {
    if (event.key === storageKey || event.key === null) {
      saved = read();
      refresh();
    }
  });
  new MutationObserver(refresh).observe(root, { attributes: true, attributeFilter: ["data-theme", "data-portal-skin"] });
  refresh();
})();
