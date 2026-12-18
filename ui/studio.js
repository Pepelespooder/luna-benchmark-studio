// Studio presentation stays independent of the runner and its live event stream.
const Studio = (() => {
  const pin = "studio.defaultTheme";
  const byId = id => document.getElementById(id);
  let currentArt;

  function scene(theme, loading) {
    if (loading && theme.loadingImage) return [theme.loadingImage];
    if (theme.headerImage) return [theme.headerImage];
    const banner = theme.banner;
    if (banner === "peek") return ["studio-art/Luna-Moonrise/peek.png"];
    if (banner === "emerald") return ["studio-art/emerald-header.png"];
    if (banner === "lunar-dark") return ["studio-art/sheet.png", 85, 236, 633, 344];
    if (Array.isArray(banner)) return ["studio-art/banners.png", 0, banner[0], 1536, banner[1] - banner[0]];
    return loading ? [theme.backgroundImageData || "luna-logo.png"] : [];
  }

  function paint(canvas, [url, x = 0, y = 0, w, h]) {
    const key = JSON.stringify([url, x, y, w, h]);
    if (currentArt === key && canvas.id === "scene") return;
    if (canvas.id === "scene") currentArt = key;
    canvas.hidden = true;
    canvas.artKey = key;
    if (!url) return;
    const image = new Image();
    image.onload = () => {
      if (canvas.artKey !== key) return;
      canvas.width = w || image.naturalWidth;
      canvas.height = h || image.naturalHeight;
      canvas.getContext("2d").drawImage(image, x, y, canvas.width, canvas.height,
        0, 0, canvas.width, canvas.height);
      canvas.hidden = false;
    };
    image.src = url;
  }

  function defaultTheme(themes) {
    return themes.find(t => t.id === localStorage.getItem(pin));
  }

  function sync(themes, theme) {
    const picker = byId("studioTheme");
    const options = themes.map(t => new Option(t.name, t.id));
    picker.replaceChildren(...options);
    picker.value = theme.id;
    byId("pinTheme").textContent = defaultTheme(themes)?.id === theme.id ? "Clear default" : "Set as default";
    byId("pinTheme").onclick = () => {
      if (defaultTheme(themes)?.id === theme.id) localStorage.removeItem(pin);
      else localStorage.setItem(pin, theme.id);
      sync(themes, theme);
    };
    paint(byId("scene"), scene(theme, false));
  }

  function splash(theme) {
    const box = byId("loading");
    box.hidden = false;
    paint(box.querySelector("canvas"), scene(theme, true));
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

  return { sync, splash, defaultTheme, scene, startup };
})();
