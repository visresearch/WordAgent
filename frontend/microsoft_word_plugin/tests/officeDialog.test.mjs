import assert from "node:assert/strict";
import test from "node:test";
import { getInitialChatZoom, getUiZoom, installUiZoom, setInitialChatZoom } from "../../shared/js/uiZoom.mjs";

import {
  createExternalLinkMessage,
  createDialogUrl,
  createTemplateDialogRequester,
  handleDialogMessage,
  openExternalLinkFromDialog,
  openOfficeDialog,
  resetDialogStateForTests,
} from "../src/officeDialog.mjs";

test("creates a document copy in the Word task pane and returns failures to the gallery", async () => {
  resetDialogStateForTests();
  const id = "12345678-1234-1234-1234-123456789abc";
  const handlers = new Map();
  const copies = [];
  const events = {
    DialogEventReceived: "event",
    DialogMessageReceived: "child-message",
    DialogParentMessageReceived: "parent-message",
  };
  const dialog = {
    addEventHandler(type, handler) { handlers.set(type, handler); },
    messageChild(message) { handlers.get(events.DialogParentMessageReceived)({ message }); },
  };
  const office = {
    EventType: events,
    context: {
      ui: {
        displayDialogAsync(_url, _options, done) {
          done({ status: "succeeded", value: dialog });
        },
        addHandlerAsync(type, handler, done) {
          handlers.set(type, handler);
          done({ status: "succeeded" });
        },
        messageParent(message) {
          return handlers.get(events.DialogMessageReceived)({ message });
        },
      },
    },
  };
  openOfficeDialog("templates", {
    office,
    baseUrl: "https://localhost:3000/taskpane.html",
    async createDocumentFromTemplate(templateId) {
      if (copies.length) throw new Error("Could not open document");
      copies.push(templateId);
    },
  });
  const request = createTemplateDialogRequester(office);
  await request(id);
  assert.deepEqual(copies, [id]);
  await assert.rejects(request(id), /Could not open document/);
  resetDialogStateForTests();
});

test("creates a same-origin URL for the requested dialog view", () => {
  assert.equal(
    createDialogUrl("setting", "https://localhost:3000/taskpane.html"),
    "https://localhost:3000/dialog.html?view=setting"
  );
});

test("Word settings and task pane exchange the starting zoom even with separate storage", t => {
  const paneStorage = new Map([["wence_word_initial_chat_zoom", "1.5"]]);
  const mount = (pathname, storage, options) => {
    globalThis.window = Object.assign(new EventTarget(), {
      location: { pathname }, innerWidth: 900, innerHeight: 600,
      localStorage: { getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value) },
    });
    const style = { zoom: "", getPropertyValue() {}, setProperty() {}, removeProperty() {} };
    globalThis.document = { documentElement: { style } };
    return installUiZoom("word", options);
  };
  let dispose = mount("/taskpane.html", paneStorage);
  t.after(() => { dispose(); delete globalThis.window; delete globalThis.document; });
  assert.equal(getUiZoom(), 1.5);
  const url = new URL(createDialogUrl("setting", "https://localhost/taskpane.html"));
  assert.equal(url.searchParams.get("initialChatZoom"), "1.5");
  dispose();

  let selected;
  dispose = mount("/dialog.html", new Map(), {
    initialChatZoom: url.searchParams.get("initialChatZoom"),
    onSelect: value => { selected = value; },
  });
  assert.equal(getInitialChatZoom(), 1.5);
  assert.equal(getUiZoom(), 1);
  setInitialChatZoom(1.25);
  assert.equal(selected, 1.25);
  assert.equal(getUiZoom(), 1);
  dispose();

  dispose = mount("/taskpane.html", paneStorage);
  const send = value => handleDialogMessage({ message: JSON.stringify({ type: "set-initial-chat-zoom", value }) });
  send(0.75);
  assert.equal(getUiZoom(), 1.5);
  send(selected);
  assert.equal(getUiZoom(), 1.25);
  dispose();
  dispose = mount("/taskpane.html", paneStorage);
  assert.equal(getUiZoom(), 1.25);
});

test("opens settings through the Office dialog API", () => {
  resetDialogStateForTests();
  let received;
  const handlers = new Map();
  const dialog = {
    addEventHandler(type, handler) {
      handlers.set(type, handler);
    },
  };
  const office = {
    AsyncResultStatus: { Succeeded: "succeeded" },
    EventType: {
      DialogEventReceived: "dialog-event",
      DialogMessageReceived: "dialog-message",
    },
    context: {
      ui: {
        displayDialogAsync(url, options, callback) {
          received = { url, options };
          callback({ status: "succeeded", value: dialog });
        },
      },
    },
  };

  assert.equal(
    openOfficeDialog("setting", {
      office,
      baseUrl: "https://localhost:3000/taskpane.html",
    }),
    true
  );
  assert.equal(received.url, "https://localhost:3000/dialog.html?view=setting");
  assert.deepEqual(received.options, {
    height: 75,
    width: 65,
    displayInIframe: true,
    promptBeforeOpen: false,
  });
  assert.equal(typeof handlers.get("dialog-event"), "function");
  assert.equal(typeof handlers.get("dialog-message"), "function");
});

test("asks the parent task pane to open external links from an Office dialog", () => {
  let message;
  const office = {
    context: {
      ui: {
        messageParent(value) {
          message = value;
        },
      },
    },
  };

  assert.equal(
    openExternalLinkFromDialog("https://example.com/docs", { office }),
    true
  );
  assert.deepEqual(JSON.parse(message), {
    type: "open-external-link",
    url: "https://example.com/docs",
  });
});

test("opens dialog external-link messages in the system browser API", () => {
  let openedUrl;
  const office = {
    context: {
      ui: {
        openBrowserWindow(url) {
          openedUrl = url;
        },
      },
    },
  };

  assert.equal(
    handleDialogMessage(
      { message: createExternalLinkMessage("https://example.com/help") },
      { office }
    ),
    true
  );
  assert.equal(openedUrl, "https://example.com/help");
});

test("never navigates the dialog when a browser popup is blocked", () => {
  assert.equal(
    openExternalLinkFromDialog("https://example.com", {
      office: undefined,
      openWindow: () => null,
    }),
    false
  );
});

test("uses a browser popup when the Office dialog API is unavailable", () => {
  resetDialogStateForTests();
  let received;
  const popup = {};

  const result = openOfficeDialog("about", {
    office: undefined,
    baseUrl: "https://localhost:3000/taskpane.html",
    openWindow(...args) {
      received = args;
      return popup;
    },
  });

  assert.equal(result, popup);
  assert.deepEqual(received, [
    "https://localhost:3000/dialog.html?view=about",
    "_blank",
    "popup=yes,width=900,height=650",
  ]);
});
