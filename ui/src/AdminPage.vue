<script setup>
import OllamaPanel from "./OllamaPanel.vue";
import MoveSource from "./MoveSource.vue";
import { tr, sourceStatus, prefs } from "./i18n";
import { ref, computed, onMounted, onUnmounted } from "vue";
import {
  Settings2,
  HardDrive,
  Server,
  FolderOpen,
  List,
  Plus,
  ScanSearch,
  PenLine,
  Trash2,
  Check,
  ArrowLeft,
  ArrowRight,
  X,
  LockKeyhole,
  Cloud,
  Archive,
  Database,
  RefreshCw,
} from "lucide-vue-next";
import { api, go, toast, size, run, me, route } from "./lib";

const types = {
  local: ["本機", "var/sources", FolderOpen],
  nas: ["異地 NAS", "NAS / sources", Server],
  heretic: ["Heretic · 8000", "8000 / outputs", Archive],
  forge: ["LoRA Forge · 6003", "6003 / outputs", Database],
  hf: ["Hugging Face", "huggingface.co", Cloud],
  upload_local: ["本機", "var/uploads", HardDrive],
  upload_nas: ["異地 NAS", "NAS / uploads", Server],
};
const settings = ref(),
  tab = ref(["ollama", "upload"].includes(route()[1]) ? route()[1] : "source"),
  edit = ref(),
  source = ref(),
  items = ref([]),
  busy = ref(false),
  loading = ref(false),
  err = ref(""),
  query = ref("");
const isTarget = computed(() => tab.value === "upload");
const disk = computed(() => settings.value?.storage);
const visible = computed(() =>
  items.value.filter((x) =>
    [x.name, x.variant, x.folder, x.format]
      .join(" ")
      .toLowerCase()
      .includes(query.value.trim().toLowerCase()),
  ),
);
const options = computed(() =>
  Object.entries(types).filter(
    ([k]) => k.startsWith("upload_") === isTarget.value,
  ),
);
async function load() {
  settings.value = await api("/admin/locations");
}
let timer,
  polling = false;
onMounted(() => {
  if (tab.value === "ollama") return;
  run(load);
  timer = setInterval(async () => {
    if (
      polling ||
      busy.value ||
      edit.value ||
      isTarget.value ||
      document.hidden
    )
      return;
    polling = true;
    try {
      await load();
      if (source.value) {
        const item = settings.value.sources.find(
          (x) => x.id === source.value.id,
        );
        if (item) await view(item, true);
        else switchTab("source");
      }
    } catch (e) {
      if (source.value) err.value = e.message;
    } finally {
      polling = false;
    }
  }, 5000);
});
onUnmounted(() => clearInterval(timer));
function work(fn) {
  if (busy.value) return;
  busy.value = true;
  return run(async () => {
    try {
      await fn();
    } finally {
      busy.value = false;
    }
  });
}
function open(x) {
  edit.value = x
    ? { ...x }
    : {
        kind: isTarget.value ? "upload_local" : "local",
        label: "",
        path: "",
        revision: "main",
      };
}
function save() {
  work(async () => {
    const x = edit.value;
    if (x.id && !isTarget.value) {
      const old = settings.value.sources.find((a) => a.id === x.id);
      if (
        (x.path !== old.path || x.revision !== old.revision) &&
        !confirm(tr("更換路徑或版本會移除舊索引，原始檔案會保留。確定繼續？"))
      )
        return;
    }
    const saved = await api(
      "/admin/locations" + (x.id ? "/" + x.id : ""),
      x,
      x.id ? "PUT" : "POST",
    );
    edit.value = null;
    await load();
    if (!isTarget.value) {
      const item = settings.value.sources.find((x) => x.id === saved.id);
      if (item) await view(item);
    }
    toast(tr("設定已儲存"));
  });
}
function remove(x) {
  if (
    confirm(
      isTarget.value
        ? tr("移除「") +
            x.label +
            tr("」設定？已匯入的版本和原始檔案都會保留。")
        : tr("移除「") +
            x.label +
            tr("」的索引？原始檔案與獨立上傳的模型會保留。"),
    )
  )
    work(async () => {
      await api("/admin/locations/" + x.id, undefined, "DELETE");
      await load();
      toast(tr("設定已移除"));
    });
}
function setDefault(x) {
  work(async () => {
    await api("/admin/default/" + x.id, {}, "PUT");
    await load();
    toast(tr("預設上傳位置已更新"));
  });
}
function switchTab(t) {
  if (t === "ollama" || tab.value === "ollama" || route()[1] === "upload") {
    go(t === "source" ? "/admin" : "/admin/" + t);
    return;
  }
  source.value = null;
  tab.value = t;
  err.value = "";
  query.value = "";
}
async function view(x, quiet = false) {
  source.value = x;
  if (!quiet) {
    items.value = [];
    loading.value = true;
    query.value = "";
  }
  try {
    const rows = await api("/admin/locations/" + x.id + "/index");
    if (source.value?.id === x.id) {
      items.value = rows;
      err.value = "";
    }
  } catch (e) {
    if (source.value?.id === x.id) err.value = e.message;
  } finally {
    if (source.value?.id === x.id) loading.value = false;
  }
}
function rescan() {
  work(async () => {
    const x = source.value;
    await api("/admin/locations/" + x.id + "/refresh", {});
    if (source.value?.id === x.id) source.value.state = "pending";
  });
}
function changeType() {
  edit.value.path = "";
  edit.value.revision = edit.value.kind === "hf" ? "main" : "";
}
const pathFor = (x) =>
  types[x.kind][1] +
  (x.path ? "/" + x.path : "") +
  (x.revision ? " @ " + x.revision : "");
</script>
<template>
  <section class="adminView" v-if="me.admin">
    <div class="row titleRow">
      <div class="adminBadge"><Settings2 /></div>
      <div>
        <h1>{{ tr("管理員設定") }}</h1>
        <p>{{ tr("管理模型來源與檔案的儲存位置") }}</p>
      </div>
      <button
        v-if="tab !== 'ollama'"
        class="outline push"
        @click="work(load)"
        :disabled="busy"
      >
        <RefreshCw />{{ tr("更新") }}
      </button>
    </div>
    <div class="tabs">
      <button @click="switchTab('source')" :class="{ on: tab === 'source' }">
        <FolderOpen />{{ tr("模型來源") }}
      </button>
      <button @click="switchTab('upload')" :class="{ on: isTarget }">
        <HardDrive />{{ tr("上傳位置") }}
      </button>
      <button @click="switchTab('ollama')" :class="{ on: tab === 'ollama' }">
        <Server />Ollama
      </button>
    </div>
    <OllamaPanel v-if="tab === 'ollama'" />
    <div class="columns" v-else-if="settings && !source">
      <section class="panel">
        <div class="row wrapRow">
          <h2>{{ isTarget ? tr("儲存位置") : tr("模型來源") }}</h2>
          <span class="number">{{
            isTarget ? disk.options.length : settings.sources.length
          }}</span><button class="primary push" @click="open()">
            <Plus />{{ isTarget ? tr("新增位置") : tr("新增來源") }}
          </button>
        </div>
        <template v-if="!isTarget">
          <div v-for="x in settings.sources" :key="x.id" class="line location">
            <div class="row grow">
              <div class="adminBadge"><component :is="types[x.kind][2]" /></div>
              <div>
                <button class="link sourceName" @click="view(x)">
                  {{ tr(x.label) }}
                </button>
                <div>
                  <small>{{ pathFor(x) }}</small>
                  <div>
                    <small v-if="x.state === 'pending'">{{
                      tr("索引更新中")
                    }}</small>
                    <small class="danger" v-else-if="x.state === 'offline'">{{
                      tr(x.error)
                    }}</small>
                    <small v-else
                      >{{ x.total }} {{ tr("個模型") }} · {{ x.ready }}
                      {{ tr("就緒") }}</small
                    >
                  </div>
                </div>
              </div>
            </div>
            <div class="row buttons">
              <button class="outline" @click="view(x)">
                <List />{{ tr("查看清單") }}
              </button>
              <button :title="tr('編輯來源')" class="icon" @click="open(x)">
                <PenLine />
              </button>
              <button :title="tr('移除來源')" class="icon" @click="remove(x)">
                <Trash2 />
              </button>
            </div>
          </div>
          <div v-if="!settings.sources.length" class="empty">
            <FolderOpen />{{ tr("新增來源後會自動建立模型清單。") }}
          </div>
        </template>
        <template v-else>
          <div class="line location" v-for="x in disk.options" :key="x.id">
            <div class="row grow">
              <div class="adminBadge"><component :is="types[x.kind][2]" /></div>
              <div class="grow">
                <div class="row wrapRow">
                  <b>{{
                    ["nas", "local"].includes(x.id) ? tr(x.label) : x.label
                  }}</b><span class="pill task" v-if="x.id === disk.default">{{
                    tr("預設")
                  }}</span>
                </div>
                <small
                  >{{
                    x.id === "local"
                      ? "var/objects"
                      : x.id === "nas"
                        ? "NAS"
                        : pathFor(x)
                  }}
                  ·
                  {{
                    x.online
                      ? tr("可用 ") + size(x.free) + " / " + size(x.total)
                      : x.id === "nas" && !disk.configured
                        ? tr("未設定")
                        : tr("離線")
                  }}</small
                >
              </div>
            </div>
            <div class="row buttons">
              <button
                v-if="x.id !== disk.default"
                :disabled="!x.online || busy"
                class="outline"
                @click="setDefault(x)"
              >
                <Check />{{ tr("設為預設") }}
              </button>
              <template v-if="x.path"
                ><button :title="tr('編輯位置')" class="icon" @click="open(x)">
                  <PenLine /></button
                ><button
                  :title="tr('移除位置')"
                  class="icon"
                  @click="remove(x)"
                >
                  <Trash2 /></button
              ></template>
            </div>
          </div>
        </template>
      </section>
      <section class="panel stack" v-if="!isTarget">
        <h3 class="row"><LockKeyhole />{{ tr("自動索引") }}</h3>
        <p>
          {{
            tr(
              "每分鐘自動更新「我的模型」。新模型預設私有，通過檔案掃描後即可下載、訓練或選擇公開。",
            )
          }}
        </p>
        <p>
          {{ tr("本機目錄位於") }} <code>var/sources</code
          >{{
            tr(
              "。8000 和 6003 讀取服務的 outputs 目錄，略過本站暫存的工作目錄。",
            )
          }}
        </p>
        <p>
          {{
            tr(
              "本機和 NAS 直接讀取原檔。Hugging Face 掃描時會逐檔下載並清除暫存。",
            )
          }}{{
            settings.token
              ? tr("已設定下載權杖。")
              : tr("尚未設定權杖，可下載公開模型。")
          }}
        </p>
        <a href="#/mine" class="back">{{ tr("我的模型") }} <ArrowRight /></a>
      </section>
      <section class="panel stack" v-else>
        <h3>{{ tr("上傳規則") }}</h3>
        <p>
          {{ tr("預設位置用於上傳與訓練產物，不影響來源索引。") }}
        </p>
        <p>
          {{
            tr(
              "既有模型和新版本會沿用原位置。要搬移檔案，請到模型頁的「模型管理」。",
            )
          }}
        </p>
        <p>
          {{ tr("更換預設位置不會搬動或刪除檔案。同一磁碟上的目錄共用容量。") }}
        </p>
      </section>
    </div>
    <div v-else-if="source" class="panel">
      <button class="link back" @click="switchTab('source')">
        <ArrowLeft />{{ tr("所有來源") }}
      </button>
      <div class="row wrapRow">
        <div class="grow">
          <h2>{{ tr(source.label) }}</h2>
          <small>{{ pathFor(source) }}</small>
        </div>
        <button
          class="outline"
          :disabled="loading || busy || source.state === 'pending'"
          @click="rescan"
        >
          <RefreshCw />{{ tr("更新索引") }}
        </button>
      </div>
      <p v-if="source.state === 'offline'" class="danger">
        {{ tr(source.error) }}
      </p>
      <p v-else-if="source.state === 'pending'">{{ tr("索引更新中") }}</p>
      <p v-else-if="source.checked">
        {{ tr("更新日期") }} ·
        {{ new Date(source.checked).toLocaleString(prefs.locale) }}
      </p>
      <div
        class="empty"
        v-if="loading || err || (!items.length && source.state === 'ready')"
      >
        <ScanSearch /><b>{{
          loading ? tr("正在讀取模型清單…") : err || tr("沒有找到相容模型")
        }}</b>
        <p v-if="!loading && !err">
          {{ tr("請確認目錄中包含完整的 Safetensors、LoRA 或 GGUF 模型。") }}
        </p>
      </div>
      <template v-else-if="items.length">
        <div class="row inventory">
          <input
            v-model="query"
            type="search"
            :placeholder="tr('搜尋名稱、格式或子目錄')"
          /><span class="pill">{{ visible.length }} {{ tr("個模型") }}</span>
        </div>
        <div class="line location" v-for="x in visible" :key="x.id">
          <div class="grow">
            <div class="row wrapRow">
              <a :href="'#/v/' + x.id"
                ><b>{{ x.name }}</b></a
              ><span class="pill task">{{ x.format }}</span
              ><small>{{ size(x.bytes) }}</small>
            </div>
            <small
              >{{
                x.folder === "."
                  ? tr(x.variant)
                  : x.folder + " · " + tr(x.variant)
              }}
              {{ x.commit ? " · " + x.commit.slice(0, 12) : "" }}</small
            >
            <details>
              <summary>
                {{ tr("檢視") }} {{ x.files.length }} {{ tr("個檔案") }}
              </summary>
              <small v-for="f in x.files" class="fileLabel">{{ f }}</small>
            </details>
          </div>
          <span
            class="pill"
            :class="{
              task: x.state === 'ready',
              danger: x.state === 'blocked',
            }"
            >{{ sourceStatus(x.state) }}</span
          >
          <MoveSource :vid="x.id" :state="x.state" />
          <a class="outline" :href="'#/v/' + x.id"
            >{{ tr("查看模型") }}<ArrowRight
          /></a>
        </div>
      </template>
    </div>
    <div v-if="edit" class="overlay" @mousedown.self="!busy && (edit = null)">
      <form class="dialog stack" @submit.prevent="save">
        <div class="row">
          <h2>
            {{ edit.id ? tr("編輯") : tr("新增")
            }}{{ isTarget ? tr("上傳位置") : tr("模型來源") }}
          </h2>
          <button class="icon push" type="button" @click="edit = null">
            <X />
          </button>
        </div>
        <label
          >{{ tr("類型")
          }}<select
            v-model="edit.kind"
            :disabled="!!edit.id"
            @change="changeType"
          >
            <option v-for="[k, v] in options" :value="k">{{ tr(v[0]) }}</option>
          </select></label
        >
        <label
          >{{ tr("顯示名稱")
          }}<input
            required
            maxlength="72"
            v-model.trim="edit.label"
            :placeholder="tr('例如 中文語言模型')"
        /></label>
        <template v-if="edit.kind === 'hf'">
          <label
            >{{ tr("Hugging Face 模型 ID")
            }}<input
              required
              :placeholder="tr('作者/模型名稱')"
              v-model.trim="edit.path"
          /></label>
          <label
            >{{ tr("分支、標籤或提交版本")
            }}<input required v-model.trim="edit.revision" placeholder="main"
          /></label>
        </template>
        <template v-else>
          <label
            >{{ tr("相對子目錄")
            }}<input
              v-model.trim="edit.path"
              :required="isTarget"
              :placeholder="
                isTarget ? tr('例如 weights/2026') : tr('留空使用根目錄')
              "
          /></label>
          <small v-if="edit.kind === 'local'">{{
            tr("本機路徑相對於 var/sources。連接 NAS 時，請選擇「異地 NAS」。")
          }}</small>
          <small
            class="danger"
            v-if="edit.kind === 'nas' && !disk.configured"
            >{{ tr("NAS 尚未設定") }}</small
          >
          <small
            >{{ pathFor(edit) }}<br />{{
              isTarget
                ? tr("儲存時會建立子目錄並檢查能否寫入。")
                : tr("請先放入模型檔案。將掃描此目錄及其下四層。")
            }}</small
          >
        </template>
        <button class="primary" :disabled="busy">{{ tr("儲存設定") }}</button>
      </form>
    </div>
  </section>
</template>
<style scoped>
.sourceName {
  font-weight: 680;
  white-space: normal;
  text-align: left;
}
.location {
  flex-wrap: wrap;
}
.location .grow {
  min-width: min(190px, 100%);
}
.adminBadge {
  display: grid;
  place-items: center;
  background: var(--mint);
  color: var(--teal);
  border-radius: 12px;
  width: 44px;
  height: 44px;
  flex: none;
}
.adminBadge .lucide {
  width: 21px;
  height: 21px;
}
.location {
  gap: 16px;
  padding: 21px 0;
}
.location:last-child {
  padding-bottom: 0;
}
.location b {
  font-size: 15px;
}
.buttons {
  gap: 6px;
  color: var(--muted);
}
.inventory {
  margin: 20px 0;
}
.inventory input {
  max-width: 380px;
}
.fileLabel {
  display: block;
}
.adminView .dialog > .row {
  margin: 0;
}
.adminView details {
  margin-top: 6px;
  font-size: 13px;
}
.adminView .titleRow p {
  margin: 4px 0 0;
}
.adminView .titleRow .adminBadge {
  width: 52px;
  height: 52px;
}
@media (max-width: 750px) {
  .location {
    align-items: stretch;
    flex-direction: column;
    gap: 10px;
  }
  .buttons {
    align-self: flex-end;
  }
  .titleRow .adminBadge {
    display: none;
  }
  .adminView .panel {
    padding: 15px;
  }
  .adminView .titleRow {
    gap: 8px;
  }
  .adminView h1 {
    font-size: 23px;
  }
  .titleRow .outline {
    margin-left: auto;
  }
}
</style>
