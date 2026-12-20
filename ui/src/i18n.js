import { reactive, watchEffect } from "vue";
import messages from "./messages.json";

export const languages = {
  "zh-TW": "繁體中文",
  "zh-CN": "简体中文",
  en: "English",
  ja: "日本語",
};
const columns = { "zh-CN": 0, en: 1, ja: 2 };
const defaults = { locale: "zh-TW", theme: "light" };
const key = "neuralforge.guest";
function guest() {
  try {
    return (
      JSON.parse(
        localStorage.getItem(key) ?? localStorage.getItem("modelbay.guest"),
      ) || defaults
    );
  } catch {
    return defaults;
  }
}
export const prefs = reactive({ ...defaults });
function apply(x) {
  prefs.locale = Object.hasOwn(languages, x.locale)
    ? x.locale
    : defaults.locale;
  prefs.theme = x.theme === "dark" ? "dark" : "light";
}
apply(guest());
watchEffect(() => {
  document.documentElement.lang = prefs.locale;
  document.documentElement.dataset.theme = prefs.theme;
});
export function tr(text) {
  return messages[text]?.[columns[prefs.locale]] ?? text;
}
let account;
export function loadPreferences(name, settings) {
  if (account === name) return;
  account = name;
  apply(settings || guest());
}
export function rememberGuest() {
  try {
    localStorage.setItem(key, JSON.stringify(prefs));
  } catch {}
}

export function sourceStatus(state) {
  return tr(
    {
      pending: "等待掃描",
      checking: "掃描中",
      ready: "就緒",
      offline: "離線",
      blocked: "檔案檢查未通過",
      waiting: "等待重試",
      replaced: "來源已更新",
    }[state],
  );
}
