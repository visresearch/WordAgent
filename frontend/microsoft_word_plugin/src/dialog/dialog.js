/* global URLSearchParams, window, document */

import "../../../shared/assets/microsoft.css";
import { createApp } from "vue";
import SettingPane from "../components/setting/SettingPane.vue";
import AboutPane from "../components/about/AboutPane.vue";
import TemplatesPane from "../../../shared/components/TemplatesPane.vue";
import api from "../components/js/api.js";
import { i18n, t } from "../i18n/index.js";
import { createTemplateDialogRequester } from "../officeDialog.mjs";

import { installUiZoom } from "../../../shared/js/uiZoom.mjs";
import { installAppearance, readOfficeScheme, receiveAppearance } from "../../../shared/js/appearance.mjs";

// A new dialog takes the parent's current preference. On reload its URL
// still describes the opening state, so restore the locally saved selection.
const reloaded = window.performance?.getEntriesByType?.("navigation")[0]?.type === "reload";
const dialogQuery = new URLSearchParams(window.location.search);
installUiZoom("word", {
  initialChatZoom: reloaded ? undefined : dialogQuery.get("initialChatZoom"),
  onSelect: value => window.Office?.context?.ui?.messageParent?.(JSON.stringify({ type: "set-initial-chat-zoom", value }))
});
installAppearance("word", {
  initialMode: reloaded ? undefined : dialogQuery.get("appearance"),
  initialScheme: dialogQuery.get("hostScheme"),
  readHost: () => readOfficeScheme(window.Office) ?? undefined,
  onSelect: mode => window.Office?.context?.ui?.messageParent?.(JSON.stringify({ type: "set-appearance", mode }))
});
window.Office?.onReady?.(() => {
  const office = window.Office;
  if (!office.EventType?.DialogParentMessageReceived || !office.context.ui?.addHandlerAsync ||
      office.context.requirements?.isSetSupported("DialogApi", "1.2") === false) return;
  office.context.ui.addHandlerAsync(office.EventType.DialogParentMessageReceived, event => {
    let message;
    try { message = JSON.parse(event.message); } catch { return; }
    if (message?.type === "appearance") receiveAppearance(message);
  });
});

const views = {
  setting: {
    component: SettingPane,
    title: "windows.settings",
  },
  about: {
    component: AboutPane,
    title: "windows.about",
  },
  templates: {
    component: TemplatesPane,
    title: "templates.title",
    props: {
      baseUrl: api.getConfig().baseURL,
      createDocument: createTemplateDialogRequester(),
      docxOnly: true,
    },
  },
};

const requestedView = dialogQuery.get("view");
const view = views[requestedView] ?? views.setting;

document.title = `${t(view.title)} - WenCe AI`;
createApp(view.component, view.props).use(i18n).mount("#app");
