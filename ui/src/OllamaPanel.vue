<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from "vue";
import {
  Download,
  RefreshCw,
  Cpu,
  Copy,
  Trash2,
  Power,
  PowerOff,
  Search,
  X,
  ChevronRight,
  ChevronLeft,
  LockKeyhole,
} from "lucide-vue-next";
import { api, size, date, toast, ollamaActions, phases } from "./lib";
import { tr } from "./i18n";

const models = ref([]),
  search = ref(""),
  loadedOnly = ref(false),
  page = ref(1),
  loading = ref(false),
  error = ref(""),
  ready = ref(false);
const dialog = ref(null),
  value = ref(""),
  busy = ref(false),
  job = ref(null),
  formError = ref("");
const loaded = computed(() => models.value.filter((x) => x.loaded));
const visible = computed(() =>
  (loadedOnly.value ? loaded.value : models.value).filter((x) =>
    [x.name, x.family, x.parameters, x.quant, x.title]
      .join(" ")
      .toLowerCase()
      .includes(search.value.toLowerCase().trim()),
  ),
);
const pages = computed(() => Math.max(1, Math.ceil(visible.value.length / 15)));
watch([search, loadedOnly], () => (page.value = 1));
watch(pages, (n) => (page.value = Math.min(page.value, n)));
const active = computed(
  () => job.value && !["done", "cancelled", "failed"].includes(job.value.phase),
);
let timer,
  closed = false,
  polling = false;
async function refresh() {
  if (loading.value) return;
  loading.value = true;
  try {
    models.value = await api("/admin/ollama");
    error.value = "";
    ready.value = true;
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
async function poll() {
  if (polling || closed || document.hidden) return;
  polling = true;
  try {
    if (active.value) {
      job.value = await api("/jobs/" + job.value.id);
      if (!active.value) await refresh();
    } else if (!dialog.value) await refresh();
  } catch (e) {
    error.value = e.message;
  } finally {
    polling = false;
  }
}
onMounted(async () => {
  await refresh();
  if (closed) return;
  timer = setInterval(() => {
    if (active.value) poll();
  }, 1200);
});
const slow = setInterval(() => {
  if (!active.value) poll();
}, 15000);
onUnmounted(() => {
  closed = true;
  clearInterval(timer);
  clearInterval(slow);
});
function open(action, row) {
  dialog.value = { action, row };
  value.value = "";
  formError.value = "";
}
async function submit() {
  if (busy.value) return;
  const { action, row } = dialog.value;
  busy.value = true;
  try {
    const model = row?.name || value.value;
    const id = await api("/admin/ollama", {
      action,
      model,
      digest: row?.digest || "",
      destination: action === "copy" ? value.value : "",
    });
    job.value = {
      id,
      phase: "ollama_queue",
      params: { action, model },
      result: {},
    };
    dialog.value = null;
    toast(tr("已加入佇列"));
  } catch (e) {
    formError.value = e.message;
  } finally {
    busy.value = false;
  }
}
const notes = {
  pull: "下載到 Ollama 的儲存空間。已存在的標籤不會被覆寫。",
  copy: "建立共用權重的新標籤，原標籤會保留。",
  load: "將模型載入記憶體並保留約 5 分鐘，可能影響其他 GPU 工作。",
  unload: "釋放記憶體可能中斷其他應用程式的推論。模型檔案會保留。",
  delete: "這會刪除 Ollama 標籤及未共用的權重。請輸入完整標籤確認。",
};
</script>
<template>
  <section class="panel stack ollama">
    <div class="row wrapRow">
      <div class="grow">
        <h2>
          Ollama <span class="number" v-if="ready">{{ models.length }}</span>
        </h2>
        <p v-if="ready">
          {{ tr("已載入") }} {{ loaded.length }} · VRAM
          {{ size(loaded.reduce((a, x) => a + x.vram, 0)) }}
        </p>
      </div>
      <button class="outline" @click="refresh" :disabled="loading">
        <RefreshCw />{{ tr("更新") }}
      </button>
      <button
        class="primary"
        @click="open('pull')"
        :disabled="!ready || !!error || active"
      >
        <Download />{{ tr(ollamaActions.pull) }}
      </button>
    </div>
    <div v-if="error" class="danger" role="alert">{{ error }}</div>
    <p v-else-if="!ready">{{ tr("正在讀取模型清單…") }}</p>
    <div class="notice" v-if="job" role="status">
      <div class="row wrapRow">
        <b>{{ tr(ollamaActions[job.params.action]) }}</b><span>{{
          job.params.model
        }}</span>
        <span class="pill" :class="{ danger: job.error }">{{
          tr(phases[job.phase])
        }}</span>
        <a class="push" href="#/jobs">{{ tr("任務中心") }}</a>
        <button
          v-if="!active"
          class="icon"
          @click="job = null"
          :aria-label="tr('關閉')"
        >
          <X />
        </button>
      </div>
      <p v-if="job.error" class="danger">{{ tr(job.error) }}</p>
      <template v-if="active && job.result.total">
        <progress
          class="full"
          :value="job.result.transferred || 0"
          :max="job.result.total"
        ></progress>
        <small
          >{{ tr("目前分層") }} · {{ size(job.result.transferred || 0) }} /
          {{ size(job.result.total) }}</small
        >
      </template>
    </div>
    <template v-if="ready">
      <div class="row wrapRow">
        <label class="filter grow"
          ><Search /><input
            type="search"
            v-model="search"
            :placeholder="tr('搜尋標籤、架構或量化格式')"
            :aria-label="tr('搜尋模型')"
        /></label>
        <button
          class="outline"
          :aria-pressed="loadedOnly"
          @click="loadedOnly = !loadedOnly"
        >
          <Cpu />{{ tr("只看已載入") }}
        </button>
      </div>
      <div>
        <div
          class="line model"
          v-for="m in visible.slice((page - 1) * 15, page * 15)"
          :key="m.name"
        >
          <div class="grow modelInfo">
            <div class="row wrapRow">
              <a v-if="m.linked" :href="'#/v/' + m.linked"
                ><b>{{ m.title }}</b></a
              >
              <b>{{ m.name }}</b>
              <span class="pill task" v-if="m.loaded"
                >{{ tr("已載入") }} · VRAM {{ size(m.vram) }}</span
              >
              <span
                v-if="m.protected"
                class="pill"
                :title="tr('此標籤由平台管理')"
                ><LockKeyhole />{{ tr("平台管理") }}</span
              >
            </div>
            <small>{{
              [m.family, m.parameters, m.quant, size(m.size)]
                .filter(Boolean)
                .join(" · ")
            }}</small>
            <details>
              <summary>{{ tr("版本資訊") }}</summary>
              <small
                >{{ tr("更新日期") }} ·
                {{ m.modified ? date(m.modified) : "—" }} ·
                {{ m.format || "—" }} · {{ tr("上下文長度") }}
                {{ m.context || "—" }}</small
              >
              <div>
                <small>SHA-256 · {{ m.digest }}</small>
              </div>
            </details>
          </div>
          <div class="row controls">
            <button
              class="outline"
              :disabled="active || !!error"
              @click="open(m.loaded ? 'unload' : 'load', m)"
            >
              <PowerOff v-if="m.loaded" /><Power v-else />{{
                tr(ollamaActions[m.loaded ? "unload" : "load"])
              }}
            </button>
            <button
              class="icon"
              :title="tr(ollamaActions.copy)"
              :aria-label="tr(ollamaActions.copy)"
              :disabled="active || !!error || m.protected"
              @click="open('copy', m)"
            >
              <Copy />
            </button>
            <button
              class="icon danger"
              :title="
                tr(
                  m.protected
                    ? '此標籤由平台管理'
                    : m.loaded
                      ? '請先釋放此模型的記憶體'
                      : ollamaActions.delete,
                )
              "
              :aria-label="tr(ollamaActions.delete)"
              :disabled="active || !!error || m.protected || m.loaded"
              @click="open('delete', m)"
            >
              <Trash2 />
            </button>
          </div>
        </div>
        <p class="empty" v-if="!visible.length">{{ tr("沒有符合的模型") }}</p>
      </div>
      <div class="row pager" v-if="pages > 1">
        <button
          class="icon"
          :disabled="page === 1"
          @click="page--"
          :aria-label="tr('上一頁')"
        >
          <ChevronLeft />
        </button>
        {{ page }} / {{ pages }}
        <button
          class="icon"
          :disabled="page === pages"
          @click="page++"
          :aria-label="tr('下一頁')"
        >
          <ChevronRight />
        </button>
      </div>
      <p>{{ tr("要匯入站內模型，請在模型頁選擇「匯入 Ollama」。") }}</p>
    </template>
    <div
      class="overlay"
      v-if="dialog"
      @mousedown.self="!busy && (dialog = null)"
      @keydown.esc="!busy && (dialog = null)"
    >
      <form
        class="dialog stack"
        role="dialog"
        aria-modal="true"
        @submit.prevent="submit"
      >
        <div class="row">
          <h2>{{ tr(ollamaActions[dialog.action]) }}</h2>
          <button
            type="button"
            class="icon push"
            :disabled="busy"
            @click="dialog = null"
            :aria-label="tr('關閉')"
          >
            <X />
          </button>
        </div>
        <b v-if="dialog.row">{{ dialog.row.name }}</b>
        <p>{{ tr(notes[dialog.action]) }}</p>
        <p
          class="danger"
          v-if="dialog.action === 'delete' && dialog.row.linked"
        >
          {{ tr("此版本將停止提供試聊與生成，站內原始檔案會保留。") }}
        </p>
        <label v-if="['delete', 'copy', 'pull'].includes(dialog.action)"
          >{{ tr(dialog.action === "copy" ? "新標籤" : "模型標籤") }}
          <input
            v-model.trim="value"
            required
            :maxlength="dialog.action === 'delete' ? 320 : 160"
            autocomplete="off"
            :placeholder="
              dialog.action === 'delete' ? dialog.row.name : 'qwen3:8b'
            "
          />
        </label>
        <p v-if="formError" class="danger">{{ formError }}</p>
        <button
          class="primary"
          :class="{ destructive: dialog.action === 'delete' }"
          :disabled="
            busy || (dialog.action === 'delete' && value !== dialog.row.name)
          "
        >
          {{ tr(ollamaActions[dialog.action]) }}
        </button>
      </form>
    </div>
  </section>
</template>
<style scoped>
.ollama {
  overflow-wrap: anywhere;
}
.model {
  padding: 16px 0;
  flex-wrap: wrap;
}
.modelInfo {
  min-width: min(320px, 100%);
}
.modelInfo summary {
  font-size: 12px;
  color: var(--teal);
  width: fit-content;
}
.controls {
  margin-left: auto;
}
.filter {
  position: relative;
  min-width: min(235px, 100%);
}
.filter input[type="search"] {
  padding-left: 40px;
  margin: 0;
}
.filter svg {
  position: absolute;
  left: 12px;
  top: 13px;
  color: var(--muted);
}
button[aria-pressed="true"],
.notice {
  background: var(--mint);
  color: var(--teal);
}
.notice {
  padding: 14px;
  border-radius: 10px;
}
.destructive {
  background: #b32642;
}
.pill svg {
  width: 12px;
  height: 12px;
}
.pager {
  margin-top: 0;
}
@media (max-width: 560px) {
  .ollama > .row:first-child .grow {
    flex-basis: 100%;
  }
  .controls {
    margin-left: 0;
  }
  .modelInfo {
    flex-basis: 100%;
  }
}
</style>
