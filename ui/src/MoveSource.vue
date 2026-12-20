<script setup>
import { ref, computed } from "vue";
import { FolderInput, ArrowRight, X, HardDrive, Info } from "lucide-vue-next";
import { api, go, toast, size } from "./lib";
import { tr } from "./i18n";
const props = defineProps({
  vid: { type: String, required: true },
  state: String,
});
const open = ref(false),
  data = ref(),
  target = ref(""),
  error = ref(""),
  saving = ref(false),
  remove = ref(false);
const selected = computed(() =>
  data.value?.targets.find((x) => x.id === target.value),
);
async function show() {
  open.value = true;
  error.value = "";
  data.value = null;
  target.value = "";
  try {
    const info = await api("/admin/index/" + props.vid + "/destinations");
    data.value = info;
    remove.value = info.removable;
  } catch (e) {
    error.value = e.message;
  }
}
function close() {
  if (!saving.value) open.value = false;
}
async function submit() {
  if (saving.value || !selected.value || selected.value.reason) return;
  saving.value = true;
  error.value = "";
  try {
    await api("/admin/index/" + props.vid + "/move", {
      target: target.value,
      remove_original: remove.value,
    });
    open.value = false;
    go("/jobs");
    toast(tr("搬移任務已建立"));
  } catch (e) {
    error.value = e.message;
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <button
    type="button"
    class="outline moveSource"
    @click="show"
    :disabled="state !== 'ready'"
    :title="
      state === 'ready' ? tr('搬移模型') : tr('來源離線或尚未通過檔案掃描')
    "
  >
    <FolderInput />{{ tr("搬移模型") }}
  </button>
  <Teleport to="body">
    <div
      v-if="open"
      class="overlay"
      @mousedown.self="close"
      @keydown.esc="close"
    >
      <form
        role="dialog"
        aria-modal="true"
        :aria-label="tr('搬移模型')"
        class="dialog stack relocation"
        @submit.prevent="submit"
      >
        <div class="row">
          <FolderInput />
          <h2>{{ tr("搬移模型") }}</h2>
          <button
            type="button"
            class="icon push"
            :aria-label="tr('關閉')"
            @click="close"
            :disabled="saving"
          >
            <X />
          </button>
        </div>
        <p v-if="!data && !error">{{ tr("讀取中…") }}</p>
        <template v-if="data">
          <div class="overview stack">
            <strong>{{ data.name }}</strong>
            <small class="row"
              ><HardDrive />{{ size(data.bytes) }} ·
              {{ tr(data.source) }}</small
            >
          </div>
          <label
            >{{ tr("目的模型來源") }}
            <select
              v-model="target"
              required
              :disabled="saving"
              @change="error = ''"
            >
              <option disabled value="">{{ tr("選擇搬移目的地") }}</option>
              <option
                v-for="x in data.targets"
                :key="x.id"
                :value="x.id"
                :disabled="!!x.reason"
              >
                {{ tr(x.label) }} ·
                {{ x.reason ? tr(x.reason) : tr("可用 ") + size(x.free) }}
              </option>
            </select>
          </label>
          <p v-if="!data.targets.some((x) => !x.reason)">
            {{ tr("沒有可寫入的目的地，請檢查來源權限與可用空間。") }}
          </p>
          <div v-if="selected" class="summary">
            <span class="row"
              ><ArrowRight />{{ tr(selected.label) }} / {{ data.folder }}</span
            >
            <small v-if="selected.create">{{ tr("將建立來源子目錄") }}</small>
          </div>
          <label class="choice" v-if="data.removable"
            ><input type="checkbox" v-model="remove" :disabled="saving" />{{
              tr("驗證成功後移除原始模型檔案")
            }}</label
          >
          <small v-else class="row"
            ><Info />{{ tr("原始位置唯讀，會保留原檔。") }}</small
          >
          <p>
            {{
              remove
                ? tr("只移除這個模型的檔案，保留其他模型共用的檔案和訓練紀錄。")
                : tr("原檔會保留在舊位置，平台只會列出新位置的模型。")
            }}
          </p>
          <small>{{ tr("模型網址、公開狀態和討論會保留。") }}</small>
        </template>
        <p class="danger" role="alert" v-if="error">{{ error }}</p>
        <div class="row actions">
          <button
            class="outline"
            type="button"
            :disabled="saving"
            @click="close"
          >
            {{ tr("取消") }}
          </button>
          <button
            class="primary"
            type="submit"
            :disabled="!selected || !!selected.reason || saving"
          >
            {{ tr("確認搬移") }}<ArrowRight />
          </button>
        </div>
      </form>
    </div>
  </Teleport>
</template>
<style scoped>
.relocation {
  overflow-wrap: anywhere;
  width: min(480px, 100%);
  gap: 15px;
}
.relocation > .row {
  margin-bottom: 0;
}
.relocation h2 {
  font-size: 19px;
}
.overview {
  gap: 4px;
  background: var(--soft);
  padding: 14px 16px;
  border-radius: 10px;
}
.summary {
  color: var(--teal);
  font-weight: 600;
}
.relocation p {
  font-size: 13px;
}
.relocation .choice {
  display: flex;
  gap: 10px;
  align-items: center;
}
.actions {
  justify-content: flex-end;
  border-top: 1px solid var(--line);
  padding-top: 16px;
}
</style>
