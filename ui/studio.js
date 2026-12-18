// Studio presentation stays independent of the runner and its live event stream.
const Studio = (() => {
  const pin = "studio.defaultTheme";
  const byId = id => document.getElementById(id);

  function asset(theme, name) {
    if (typeof name !== "string") return "";
    const value = theme.assets?.[name];
    return typeof value === "string" && /^(data:image\/[\w+.-]+;base64,|studio-art\/)/.test(value) ? value : "";
  }

  // Resolve a fresh set on every navigation, so a page never inherits the
  // previous page's images, palette or interaction states.
  function forPage(theme, view) {
    const page = theme.pages?.[view] || {};
    const vars = {...theme.vars, ...page.vars};
    const texture = (key, name) => {
      const url = asset(theme, name);
      if (url) vars[key] = 'url("' + url + '")';
    };
    for (const role of ["primary", "secondary", "danger", "navigation"]) {
      for (const state of ["normal", "hover", "pressed", "disabled", "selected"]) {
        texture("--skin-" + role + "-" + state, theme.buttons?.[role]?.[state]);
      }
    }
    texture("--card-texture", page.panel ?? theme.panel);
    texture("--card-frame", page.frame ?? theme.frame);
    texture("--sidebar-texture", theme.sidebar);
    const wallpaper = asset(theme, page.wallpaper);
    const header = asset(theme, page.header);
    return {...theme, vars, page, wallpaper,
      backgroundImageData: wallpaper || theme.backgroundImageData,
      headerImage: header || theme.headerImage,
      headerLayout: page.headerLayout || theme.headerLayout,
      showHeader: page.header !== false && (view === "benchmarks" || !!header)};
  }

  function scene(theme, loading) {
    if (loading && asset(theme, theme.splash)) return [asset(theme, theme.splash)];
    if (loading && theme.loadingImage) return [theme.loadingImage];
    if (theme.headerImage) return [theme.headerImage];
    const banner = theme.banner;
    if (banner === "peek") return ["studio-art/Luna-Moonrise/peek.png"];
    if (banner === "emerald") return ["studio-art/emerald-header.png"];
    if (banner === "lunar-dark") return ["studio-art/sheet.png", 85, 236, 633, 344];
    if (Array.isArray(banner)) return ["studio-art/banners.png", 0, banner[0], 1536, banner[1] - banner[0]];
    return loading ? [theme.backgroundImageData || "luna-logo.png"] : [];
  }

  // Keep the original crop for every resize. A single large reduction in
  // WebKitGTK can skip entire outlines, even with smoothing enabled.
  function sample(canvas, source, x, y, w, h, width, height) {
    while (w > width * 2 || h > height * 2) {
      const half = document.createElement("canvas");
      half.width = Math.max(width, Math.ceil(w / 2));
      half.height = Math.max(height, Math.ceil(h / 2));
      const context = half.getContext("2d");
      context.imageSmoothingEnabled = true;
      context.drawImage(source, x, y, w, h, 0, 0, half.width, half.height);
      source = half;
      x = y = 0;
      w = half.width;
      h = half.height;
    }
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    context.imageSmoothingEnabled = true;
    context.imageSmoothingQuality = "high";
    context.drawImage(source, x, y, w, h, 0, 0, width, height);
  }

  // Crop before scaling so a wide banner never allocates a wallpaper-sized buffer.
  function placement(w, h, boxWidth, boxHeight, fit, focus = 0.5) {
    if (fit === "cover") {
      const scale = Math.max(boxWidth / w, boxHeight / h);
      const sw = boxWidth / scale;
      const sh = boxHeight / scale;
      return [(w - sw) * focus, (h - sh) / 2, sw, sh, boxWidth, boxHeight];
    }
    const scale = Math.min(boxWidth / w, boxHeight / h);
    return [0, 0, w, h, Math.max(1, Math.round(w * scale)), Math.max(1, Math.round(h * scale))];
  }

  function paint(canvas, [url, x = 0, y = 0, w, h], fit = "contain", focus = 0.5) {
    const key = JSON.stringify([url, x, y, w, h, fit, focus]);
    if (canvas.artKey === key) return;
    canvas.observer?.disconnect();
    canvas.observer = null;
    canvas.redraw = null;
    canvas.artKey = key;
    canvas.hidden = true;
    if (!url) return;
    const image = new Image();
    image.onload = () => {
      if (canvas.artKey !== key) return;
      w ??= image.naturalWidth;
      h ??= image.naturalHeight;
      canvas.hidden = false;
      let lastSize;
      function render() {
        if (canvas.artKey !== key || !canvas.clientWidth || !canvas.clientHeight) return;
        const ratio = window.devicePixelRatio || 1;
        const width = Math.round(canvas.clientWidth * ratio);
        const height = Math.round(canvas.clientHeight * ratio);
        if (lastSize === width + "x" + height) return;
        lastSize = width + "x" + height;
        const [dx, dy, sw, sh, dw, dh] = placement(w, h, width, height, fit, focus);
        sample(canvas, image, x + dx, y + dy, sw, sh, dw, dh);
      }
      canvas.redraw = render;
      render();
      let timer;
      canvas.observer = new ResizeObserver(() => {
        clearTimeout(timer);
        timer = setTimeout(render, 65);
      });
      canvas.observer.observe(canvas);
    };
    image.src = url;
  }

  // A move between monitors can change pixel density without resizing the layout.
  function watchDensity() {
    const query = window.matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`);
    query.addEventListener("change", () => {
      document.querySelectorAll("canvas").forEach(canvas => canvas.redraw?.());
      watchDensity();
    }, { once: true });
  }
  if (typeof window !== "undefined" && window.matchMedia) watchDensity();

  let activePack;
  function pageArt(view, root) {
    if (!activePack) return;
    const {page} = activePack;
    const image = asset(activePack, page.illustration);
    if (!image) return;
    const target = {
      benchmarks: ".queue-empty", builds: ".builds-empty", results: ".results-empty",
      settings: ".appearance-card", director: ".view", gates: ".view"
    }[view];
    const host = target && root.querySelector(target);
    if (!host) return;
    const slot = document.createElement("div");
    slot.className = "mascot";
    slot.dataset.align = ["left", "center", "right"].includes(page.align) ? page.align : "right";
    if (Number.isFinite(page.height)) {
      slot.style.setProperty("--art-height", Math.max(48, Math.min(138, page.height)) + "px");
    }
    slot.setAttribute("aria-hidden", "true");
    const canvas = document.createElement("canvas");
    slot.append(canvas);
    if (view === "benchmarks" && page.align !== "right") host.prepend(slot);
    else host.append(slot);
    paint(canvas, [image]);
  }

  function defaultTheme(themes) {
    return themes.find(t => t.id === localStorage.getItem(pin));
  }

  function wirePicker(themes, theme, selectTheme) {
    const picker = byId("studioTheme");
    const options = themes.map(t => new Option(t.name, t.id));
    picker.replaceChildren(...options);
    picker.value = theme.id;
    picker.onchange = () => selectTheme(picker.value);
    byId("pinTheme").textContent = defaultTheme(themes)?.id === theme.id ? "Clear default" : "Set as default";
    byId("pinTheme").onclick = () => {
      if (defaultTheme(themes)?.id === theme.id) localStorage.removeItem(pin);
      else localStorage.setItem(pin, theme.id);
      wirePicker(themes, theme, selectTheme);
    };
  }

  const buttonRoles = {
    primary: ".btn-primary, #runSelectedBuild",
    secondary: ".btn:not(.btn-primary, .btn-danger, #runSelectedBuild)",
    danger: ".btn-danger",
    navigation: ".nav-item"
  };

  function buttonStyles(vars) {
    const rules = [];
    for (const [role, selector] of Object.entries(buttonRoles)) {
      for (const [state, suffix] of Object.entries({
        normal: "", selected: ".active", hover: ":hover", pressed: ":active", disabled: ":disabled"
      })) {
        const variable = "--skin-" + role + "-" + state;
        if (vars[variable]) {
          rules.push(`body :is(${selector})${suffix} { background-image: var(${variable}) !important; background-size: 100% 100% !important; }`);
        }
      }
    }
    return rules.join("\n");
  }

  function sync(theme) {
    const styles = byId("packButtons");
    const rules = buttonStyles(theme.vars);
    if (styles.textContent !== rules) styles.textContent = rules;
    activePack = theme;
    document.body.classList.toggle("themed-frame", Boolean(theme.vars["--card-frame"]));
    const logo = document.querySelector(".brand-logo");
    const custom = asset(theme, theme.logo);
    logo.classList.toggle("custom-logo", !!custom);
    paint(logo, custom ? [custom] : ["luna-logo.png", 160, 160, 1680, 1680]);
    for (const button of document.querySelectorAll("#nav [data-view]")) {
      const icon = asset(theme, theme.pages?.[button.dataset.view]?.icon);
      let canvas = button.querySelector("canvas");
      if (!icon) {
        canvas?.remove();
        continue;
      }
      if (!canvas) {
        canvas = document.createElement("canvas");
        canvas.setAttribute("aria-hidden", "true");
        button.prepend(canvas);
      }
      paint(canvas, [icon]);
    }
    const side = theme.showHeader && theme.headerLayout === "side";
    document.body.classList.toggle("side-header", side);
    paint(byId("scene"), theme.showHeader ? scene(theme, false) : [], side ? "contain" : "cover",
      theme.id === "nebula" ? 0.88 : 0.78);
  }

  function splash(theme) {
    const box = byId("loading");
    box.hidden = false;
    const side = theme.loadingLayout === "side";
    document.body.classList.toggle("side-splash", side);
    box.querySelector("strong").textContent = theme.loadingTitle || "LUNA Benchmark Studio";
    paint(box.querySelector("canvas"), scene(theme, true), side ? "contain" : "cover",
      theme.id === "nebula" ? 0.88 : 0.78);
    box.querySelector("span").textContent = theme.loadingCaption || theme.name;
    if (!document.body.classList.contains("startup")) setTimeout(() => { box.hidden = true; }, 950);
  }

  async function startup() {
    const theme = await window.__TAURI__.core.invoke("startup_appearance", { pinned: localStorage.getItem(pin) });
    if (!theme) return;
    for (const [key, value] of Object.entries(theme.vars || {})) {
      if (/^--[A-Za-z0-9_-]+$/.test(key)) document.documentElement.style.setProperty(key, value);
    }
    document.body.dataset.themeId = theme.id;
    splash(theme);
  }

  return { buttonStyles, forPage, placement, paint, pageArt, sync, wirePicker, splash, defaultTheme, scene, startup };
})();
