import { tr, prefs, loadPreferences } from "./i18n";
import { reactive, ref } from "vue";
export const me = reactive({ name: null, following: [] }),
  status = ref(""),
  modal = ref(""),
  current = ref(location.hash.slice(1) || "/"),
  refresh = ref(0);
let timer;
export function toast(s) {
  status.value = s;
  clearTimeout(timer);
  timer = setTimeout(() => (status.value = ""), 4200);
}
export function go(s) {
  modal.value = "";
  location.hash = s;
}
export function login() {
  if (me.name) return true;
  modal.value = "login";
  return false;
}
export async function api(path, data, method, raw = false) {
  const controller = new AbortController();
  const timeout = raw
    ? 300000
    : path === "/me" || path.startsWith("/services")
      ? 4000
      : 12000;
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const res = await fetch("/api" + path, {
      signal: controller.signal,
      method: method || (data !== undefined ? "POST" : "GET"),
      headers: {
        "X-Hub": "1",
        ...(raw ? {} : { "Content-Type": "application/json" }),
      },
      body: raw ? data : JSON.stringify(data),
    });
    const x = await res.json();
    if (!res.ok)
      throw new Error(
        typeof x.detail === "string"
          ? tr(x.detail)
          : x.detail?.map((e) => e.loc.at(-1) + " " + e.msg).join("、") ||
              tr("連線失敗"),
      );
    return x;
  } catch (e) {
    if (controller.signal.aborted) throw Error(tr("連線逾時，請確認服務狀態"));
    if (e instanceof TypeError || e instanceof SyntaxError)
      throw Error(tr("連線失敗"));
    throw e;
  } finally {
    clearTimeout(timer);
  }
}
export async function run(fn) {
  try {
    return await fn();
  } catch (e) {
    toast(e.message);
  }
}
export async function identity() {
  const data = await api("/me");
  loadPreferences(data.name, data.preferences);
  Object.assign(me, data);
}
export function size(n) {
  const k = Math.max(0, Math.floor(Math.log2(+n || 1) / 10));
  return (
    (n / 1024 ** k).toFixed(k === 0 ? 0 : 1) +
    " " +
    ["B", "KB", "MB", "GB", "TB"][k]
  );
}
export function date(s) {
  return new Date(s).toLocaleDateString(prefs.locale, {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
}
export function age(s) {
  const m = Math.floor((Date.now() - new Date(s)) / 60000);
  if (m < 1) return tr("剛剛");
  const fmt = new Intl.RelativeTimeFormat(prefs.locale);
  return m < 60
    ? fmt.format(-m, "minute")
    : m < 1440
      ? fmt.format(-Math.floor(m / 60), "hour")
      : m < 43200
        ? fmt.format(-Math.floor(m / 1440), "day")
        : date(s);
}
export const ollamaActions = {
  pull: "下載模型",
  copy: "複製標籤",
  load: "載入模型",
  unload: "釋放記憶體",
  delete: "刪除標籤",
};
export function canImport(x) {
  const files = x.files.map((f) => f.path);
  return x.card.format === "GGUF"
    ? files.some((f) => f.endsWith(".gguf"))
    : x.card.format === "Safetensors" &&
        files.some((f) =>
          [
            "tokenizer.json",
            "tokenizer.model",
            "spiece.model",
            "vocab.json",
          ].includes(f),
        ) &&
        files.some((f) =>
          ["model.safetensors", "model.safetensors.index.json"].includes(f),
        );
}
export const kinds = {
  ollama: "Ollama",
  store: "掃描與儲存",
  ingest: "來源匯入",
  move: "搬移模型",
  relocate: "搬移模型來源",
  restore: "還原版本",
  train: "LoRA 微調",
  process: "Heretic 模型處理",
  generate: "生成訓練資料",
  build: "組建訓練資料",
  merge: "合併 LoRA",
  import: "匯入 Ollama",
  eval: "能力評測",
  behavior: "模型行為掃描",
  chat: "生成試聊",
};
export const phases = {
  ollama_queue: "排隊中",
  ollama_running: "執行中",
  offline: "等待儲存空間",
  queued: "排隊中",
  preparing: "準備檔案",
  ready: "等待 GPU",
  dispatching: "派送中",
  running: "執行中",
  unknown: "核對中",
  saving: "檔案檢查與回存",
  waiting: "待回存",
  done: "已完成",
  failed: "失敗",
  cancelled: "已取消",
};
export const color = (n) =>
  [...n].reduce((total, c) => total + c.charCodeAt(0), 0) % colorTags.length;
export function route() {
  return current.value.split("?")[0].split("/").slice(1);
}
export function params() {
  return Object.fromEntries(new URLSearchParams(current.value.split("?")[1]));
}
export const colorTags = [
  "#0f9387",
  "#ea7452",
  "#7065ce",
  "#2483c7",
  "#b75798",
  "#c67a19",
  "#4b924b",
  "#2378a0",
];
export async function toggleMark(o, kind) {
  if (!login()) return;
  const id = kind === "follow" ? o.owner : o.repo;
  const on =
    kind === "follow" ? !me.following.includes(id) : !o.marks.includes(kind);
  await api("/marks/" + kind + "/" + id + "?on=" + on, {}, "PUT");
  if (kind === "follow") await identity();
  else {
    o.marks = o.marks.filter((m) => m !== kind);
    if (on) o.marks.push(kind);
    if (kind === "like") o.likes += on ? 1 : -1;
  }
  toast(tr(on ? "已加入" : "已取消"));
}
