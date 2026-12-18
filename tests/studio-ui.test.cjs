const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const themes = require("../src-tauri/studio-themes.json");

function studio(pin) {
  const code = fs.readFileSync(require.resolve("../ui/studio.js"), "utf8");
  return vm.runInNewContext(code + "\nStudio", {localStorage: {getItem: () => pin}});
}

test("all Studio banners use distinct crops or files separate from the wallpaper", () => {
  const ui = studio();
  const scenes = themes.map(theme => {
    const scene = ui.scene(theme, false);
    assert.notEqual(scene[0], theme.backgroundImageData);
    assert.ok(scene[0]);
    return JSON.stringify(scene);
  });
  assert.equal(new Set(scenes).size, themes.length);
  assert.equal(ui.scene({banner: "peek"}, false)[0], "studio-art/Luna-Moonrise/peek.png");
});

test("custom splash and header artwork are independent", () => {
  const ui = studio();
  const theme = {headerImage: "hero.png", loadingImage: "splash.png"};
  assert.equal(ui.scene(theme, true)[0], "splash.png");
  assert.equal(ui.scene(theme, false)[0], "hero.png");
  assert.equal(ui.scene({}, true)[0], "luna-logo.png");
});

test("missing startup packs fall back to the current preference", () => {
  assert.equal(studio("frostbyte").defaultTheme(themes).name, "Frostbyte");
  assert.equal(studio("removed").defaultTheme(themes), undefined);
});

test("only the compact splash is visible at startup", () => {
  const { windows } = require("../src-tauri/tauri.conf.json").app;
  const splash = windows.find(window => window.label === "splash");
  const dashboard = windows.find(window => window.label === "main");
  assert.equal(dashboard.visible, false);
  assert.notEqual(splash.visible, false);
  assert.deepEqual([splash.width, splash.height], [500, 220]);
  assert.equal(splash.resizable, false);
  assert.equal(splash.center, true);
  assert.ok(fs.existsSync(require.resolve("../ui/" + splash.url)));
});

test("Settings contains the only theme selector", () => {
  const html = fs.readFileSync(require.resolve("../ui/index.html"), "utf8");
  const app = fs.readFileSync(require.resolve("../ui/app.js"), "utf8");
  assert.doesNotMatch(html, /studioTheme|pinTheme/);
  assert.equal(app.match(/id="studioTheme"/g).length, 1);
  assert.equal(app.match(/id="pinTheme"/g).length, 1);
  assert.doesNotMatch(app, /settingsTheme/);
});

test("each ported palette styles buttons, fields, selection and chart series", () => {
  for (const { name, vars } of themes) {
    for (const key of ["button", "cta-gradient", "cta-hover", "cta-pressed", "field",
      "selection", "chart-current", "chart-reference", "green", "amber"]) {
      assert.match(vars["--" + key], /^#[0-9a-f]{6}$/i, name + " " + key);
    }
  }
});

test("artwork scales proportionally at both normal and high display density", () => {
  const { placement } = studio();
  assert.deepEqual([...placement(1448, 1086, 190, 138, "contain")], [0, 0, 1448, 1086, 184, 138]);
  assert.deepEqual([...placement(1448, 1086, 380, 276, "contain")], [0, 0, 1448, 1086, 368, 276]);
  assert.deepEqual([...placement(1600, 400, 600, 200, "cover", 0.75)], [300, 0, 1200, 400, 600, 200]);
});

test("large reductions use intermediate samples and redraw from the source on density changes", () => {
  const draws = [];
  const canvas = () => ({
    clientWidth: 100, clientHeight: 100,
    getContext: () => ({drawImage: (...args) => draws.push(args)})
  });
  const window = {devicePixelRatio: 1};
  const code = fs.readFileSync(require.resolve("../ui/studio.js"), "utf8");
  const ui = vm.runInNewContext(code + "\nStudio", {
    window, document: {createElement: canvas},
    Image: class {
      set src(url) { this.naturalWidth = this.naturalHeight = 1600; this.onload(); }
    },
    ResizeObserver: class { observe() {} }
  });
  const target = canvas();
  ui.paint(target, ["logo.png"]);
  assert.deepEqual(draws.map(args => args[7]), [800, 400, 200, 100]);
  window.devicePixelRatio = 2;
  target.redraw();
  assert.equal(draws[4][0], draws[0][0]);
  assert.equal(target.width, 200);
});

test("page overrides and artwork stay scoped to their pack and view", () => {
  const ui = studio();
  const pack = {
    vars: {"--accent": "#123456"}, assets: {art: "data:image/png;base64,YQ=="},
    pages: {results: {header: "art", wallpaper: "art", vars: {"--accent": "#ffffff"}}}
  };
  const results = ui.forPage(pack, "results");
  assert.equal(results.showHeader, true);
  assert.equal(results.backgroundImageData, pack.assets.art);
  assert.equal(results.vars["--accent"], "#ffffff");
  const builds = ui.forPage(pack, "builds");
  assert.equal(builds.showHeader, false);
  assert.equal(builds.backgroundImageData, undefined);
  assert.equal(builds.vars["--accent"], "#123456");
});

test("button skins bind supported states only and missing assets use normal controls", () => {
  const ui = studio();
  const pack = {
    assets: {art: "data:image/png;base64,YQ=="},
    buttons: {primary: {normal: "art", hover: "art", pressed: "missing"}, navigation: {selected: "art"}}
  };
  const rules = ui.buttonStyles(ui.forPage(pack, "settings").vars);
  assert.match(rules, /--skin-primary-normal/);
  assert.match(rules, /--skin-primary-hover/);
  assert.match(rules, /--skin-navigation-selected/);
  assert.doesNotMatch(rules, /--skin-primary-pressed/);
  assert.equal(ui.buttonStyles(ui.forPage({}, "settings").vars), "");
});

test("Relay and Moonrise ship complete named artwork sets", () => {
  const path = require("node:path");
  for (const filename of ["../examples/themes/relay.json", "../assets/themes/Luna-Moonrise/luna-moonrise.json"]) {
    const theme = require(filename);
    for (const image of Object.values(theme.assets)) {
      assert.ok(fs.existsSync(path.join(path.dirname(require.resolve(filename)), image)), image);
    }
    for (const role of Object.values(theme.buttons)) {
      for (const image of Object.values(role)) assert.ok(theme.assets[image], image);
    }
    if (theme.splash) assert.ok(theme.assets[theme.splash]);
    for (const page of Object.values(theme.pages)) {
      for (const field of ["illustration", "header", "wallpaper", "icon"]) {
        if (page[field]) assert.ok(theme.assets[page[field]], page[field]);
      }
    }
  }
});
