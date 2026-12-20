<script setup>
import { ref, computed, onMounted, onUnmounted } from "vue";
import {
  Languages,
  Moon,
  Sun,
  RefreshCw,
  X,
  ChevronDown,
  Activity,
} from "lucide-vue-next";
import { api, me, modal, run } from "./lib";
import { languages, prefs, rememberGuest, tr } from "./i18n";
const states = {
  ready: "就緒",
  busy: "忙碌",
  offline: "離線",
  timeout: "逾時",
  unavailable: "尚未就緒",
  disabled: "未啟用",
  unconfigured: "未設定",
  checking: "檢查中",
};
const names = {
  heretic: "Heretic",
  forge: "LoRA Forge",
  ollama: "Ollama",
  scanner: "ClamAV",
  nas: "NAS",
  hf: "Hugging Face",
};
const services = ref([]),
  lost = ref(false),
  pending = ref(false),
  saving = ref(false);
const active = computed(() =>
  services.value.filter((s) => !["disabled", "unconfigured"].includes(s.state)),
);
const healthy = computed(
  () => active.value.filter((s) => ["ready", "busy"].includes(s.state)).length,
);
const loading = computed(
  () =>
    pending.value || (!lost.value && services.value.some((s) => s.checking)),
);
const summary = computed(() =>
  lost.value
    ? "offline"
    : !active.value.length || active.value.some((s) => s.state === "checking")
      ? "checking"
      : healthy.value === active.value.length
        ? "ready"
        : "unavailable",
);
let timer,
  disposed = false;
async function poll(force = false) {
  if (disposed || pending.value) return;
  clearTimeout(timer);
  pending.value = true;
  try {
    services.value = await api("/services" + (force ? "?refresh=true" : ""));
    lost.value = false;
  } catch {
    lost.value = true;
  } finally {
    pending.value = false;
    if (!disposed)
      timer = setTimeout(() => poll(), loading.value ? 1000 : 10000);
  }
}
function show() {
  modal.value = "services";
  poll();
}
onMounted(() => poll());
onUnmounted(() => {
  disposed = true;
  clearTimeout(timer);
});
async function update(change) {
  if (saving.value) return;
  const previous = { ...prefs };
  Object.assign(prefs, change);
  if (!me.name) {
    rememberGuest();
    return;
  }
  saving.value = true;
  try {
    const account = me.name;
    const saved = await run(() => api("/preferences", { ...prefs }, "PUT"));
    if (!saved && account === me.name) Object.assign(prefs, previous);
  } finally {
    saving.value = false;
  }
}
const themeLabel = computed(() =>
  prefs.theme === "dark" ? tr("切換為白色主題") : tr("切換為黑色主題"),
);
</script>
<template>
  <div class="utilities">
    <div class="row wrap">
      <button class="serviceToggle" @click="show" :data-state="summary">
        <i class="signal" />{{ tr("服務狀態") }}
        <span v-if="lost">{{ tr("連線失敗") }}</span>
        <span v-else-if="active.length"
          >{{ healthy }}/{{ active.length }} {{ tr("已連線") }}</span
        >
        <ChevronDown />
      </button>
      <label class="row push language"
        ><Languages /><select
          :aria-label="tr('介面語言')"
          :disabled="saving"
          :value="prefs.locale"
          @change="update({ locale: $event.target.value })"
        >
          <option v-for="(label, code) in languages" :value="code">
            {{ label }}
          </option>
        </select></label
      >
      <button
        class="theme"
        :title="themeLabel"
        :aria-label="themeLabel"
        :disabled="saving"
        @click="update({ theme: prefs.theme === 'dark' ? 'light' : 'dark' })"
      >
        <Sun v-if="prefs.theme === 'dark'" /><Moon v-else />
      </button>
    </div>
  </div>
  <div class="overlay" v-if="modal === 'services'" @mousedown.self="modal = ''">
    <section
      class="dialog serviceList"
      role="dialog"
      aria-modal="true"
      aria-labelledby="serviceTitle"
    >
      <div class="row">
        <Activity />
        <h2 id="serviceTitle">{{ tr("服務狀態") }}</h2>
        <button class="icon push" :aria-label="tr('關閉')" @click="modal = ''">
          <X />
        </button>
      </div>
      <p v-if="lost" role="alert">{{ tr("無法取得最新狀態，正在重試。") }}</p>
      <div
        v-else
        v-for="s in services"
        :key="s.id"
        class="line"
        :data-state="s.state"
      >
        <i class="signal" />
        <div>
          <b>{{ names[s.id] }}</b><small v-if="s.port"> · {{ s.port }}</small>
          <small
            v-if="s.checked && !['disabled', 'unconfigured'].includes(s.state)"
            class="lastCheck"
          >
            {{ new Date(s.checked).toLocaleTimeString(prefs.locale)
            }}<template
              v-if="s.latency != null && ['ready', 'busy'].includes(s.state)"
            >
              · {{ s.latency }} ms</template
            >
          </small>
        </div>
        <b class="push">{{ tr(states[s.state]) }}</b>
      </div>
      <div class="row bottom">
        <small>{{ tr("每 15 秒自動檢查") }}</small>
        <button class="outline push" :disabled="loading" @click="poll(true)">
          <RefreshCw />{{ loading ? tr("檢查中") : tr("重新檢查") }}
        </button>
      </div>
    </section>
  </div>
</template>
<style scoped>
.utilities {
  font-size: 13px;
  color: var(--muted);
  background: var(--surface);
  border-bottom: 1px solid var(--line);
}
.utilities > .row {
  height: 40px;
}
.utilities .lucide {
  width: 15px;
}
.serviceToggle,
.language,
.theme {
  height: 100%;
}
.serviceToggle span {
  color: var(--muted);
  font-weight: 450;
}
.serviceToggle,
.language select,
.theme {
  color: var(--ink);
}
.language {
  gap: 4px;
}
.language select {
  padding: 0;
  margin: 0;
  border: 0;
  font-size: 13px;
  width: auto;
  background: var(--surface);
}
.theme {
  padding-left: 13px;
  border-left: 1px solid var(--line);
  height: 20px;
}
[data-state] {
  --signal: var(--muted);
}
[data-state="ready"] {
  --signal: var(--teal);
}
[data-state="offline"],
[data-state="timeout"] {
  --signal: var(--danger);
}
[data-state="busy"],
[data-state="unavailable"] {
  --signal: var(--amber);
}
.signal {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--signal);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--signal) 12%, transparent);
  margin: 0 4px;
  flex-shrink: 0;
}
.lastCheck {
  display: block;
}
.line b.push {
  color: var(--signal);
}
.bottom {
  margin-top: 18px;
}
@media (max-width: 490px) {
  .serviceToggle span {
    display: none;
  }
  .utilities > .row {
    gap: 7px;
  }
  .serviceToggle {
    gap: 4px;
  }
  .theme {
    padding-left: 8px;
  }
}
</style>
