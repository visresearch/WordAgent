import assert from "node:assert/strict";
import test from "node:test";
import { getAppearanceMode, installAppearance, readOfficeScheme, receiveAppearance, setAppearanceMode } from "../../shared/js/appearance.mjs";
import { createDialogUrl, handleDialogMessage } from "../src/officeDialog.mjs";

test("Word uses the Office UI theme, including older hosts with only a background color", () => {
  const read = officeTheme => readOfficeScheme({ context: { officeTheme } });
  assert.equal(read({ isDarkTheme: false, bodyBackgroundColor: "#000000" }), "light");
  assert.equal(read({ isDarkTheme: true }), "dark");
  assert.equal(read({ bodyBackgroundColor: "#242424" }), "dark");
  assert.equal(read({ bodyBackgroundColor: "#ffffff" }), "light");
  assert.equal(read({}), null);
});

test("Word dialog and task pane retain selections across host changes and reloads", async (t) => {
  const storage = new Map();
  const dataset = {};
  let hostScheme = "dark";
  const media = { matches: false, addListener() {}, removeListener() {} };
  globalThis.window = Object.assign(new EventTarget(), {
    matchMedia: () => media, setInterval: () => 1, clearInterval() {},
    localStorage: { getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value) }
  });
  globalThis.document = Object.assign(new EventTarget(), { documentElement: { dataset } });
  const install = () => installAppearance("word", { readHost: () => hostScheme });
  let dispose = install();
  t.after(() => { dispose(); delete globalThis.document; delete globalThis.window; });
  await Promise.resolve();
  assert.equal(getAppearanceMode(), "host");
  assert.equal(dataset.addinTheme, "dark");
  const url = new URL(createDialogUrl("setting", "https://localhost/taskpane.html"));
  assert.equal(url.searchParams.get("hostScheme"), "dark");
  assert.equal(url.searchParams.get("appearance"), "host");

  handleDialogMessage({ message: JSON.stringify({ type: "set-appearance", mode: "light" }) });
  assert.equal(dataset.addinTheme, "light");
  dispose();
  dispose = install();
  assert.equal(getAppearanceMode(), "light");
  assert.equal(dataset.addinTheme, "light");

  receiveAppearance({ mode: "host", hostScheme: "dark" });
  assert.equal(dataset.addinTheme, "dark");
  hostScheme = null;
  window.dispatchEvent(new Event("focus"));
  await Promise.resolve();
  assert.equal(dataset.addinTheme, "light");
  setAppearanceMode("unsupported");
  assert.equal(getAppearanceMode(), "host");
});
