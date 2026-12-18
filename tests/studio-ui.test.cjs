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
