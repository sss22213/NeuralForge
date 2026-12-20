<script setup>
import { tr } from "./i18n";
import PlaceOptions from "./PlaceOptions.vue";
import { ref, onMounted, onUnmounted, computed } from "vue";
import {
  UploadCloud,
  Folder,
  FilePlus,
  Trash,
  Pause,
  LockKeyhole,
} from "lucide-vue-next";
import { api, go, params, run, toast, size } from "./lib";
const card = ref({
  task: tr("文字生成"),
  language: tr("繁體中文"),
  license: "",
  format: "Safetensors",
  readme: "",
});
const name = ref(""),
  tag = ref("v1"),
  place = ref("local"),
  drafts = ref([]),
  files = ref([]),
  active = ref(""),
  busy = ref(false),
  progress = ref(0),
  message = ref(""),
  disk = ref({}),
  from = params().from;
const total = computed(() => files.value.reduce((s, f) => s + f.size, 0));
let pause = false;
onMounted(() =>
  run(async () => {
    drafts.value = await api("/drafts");
    if (from) {
      const v = await api("/v/" + from);
      card.value = { ...v.card, notes: "" };
      name.value = v.name;
      tag.value = "";
      place.value = v.place;
    }
    disk.value = await api("/storage");
    if (!from && !active.value) place.value = disk.value.default;
  }),
);
onUnmounted(() => (pause = true));
function choose(list) {
  files.value = Array.from(list);
  progress.value = 0;
  message.value = "";
}
function path(f) {
  return f.webkitRelativePath?.split("/").slice(1).join("/") || f.name;
}
function resume(d) {
  active.value = d.id;
  name.value = d.name;
  tag.value = d.tag;
  card.value = d.card;
  place.value = d.place;
  choose([]);
  message.value = tr("請重新選擇原始檔案。已傳完的分段會自動略過。");
}
function discard(d) {
  if (confirm(tr("確定刪除草稿及已上傳的分段？")))
    run(async () => {
      await api("/drafts/" + d.id, undefined, "DELETE");
      location.reload();
    });
}
async function chunkHash(blob) {
  if (globalThis.crypto?.subtle) {
    const result = await crypto.subtle.digest(
      "SHA-256",
      await blob.arrayBuffer(),
    );
    return Array.from(new Uint8Array(result), (b) =>
      b.toString(16).padStart(2, "0"),
    ).join("");
  }
  // LAN HTTP origins lack Web Crypto. Yield between slices of large upload parts.
  const { sha256 } = await import("@noble/hashes/sha2.js");
  const hash = sha256.create();
  const step = 2 * 1024 * 1024;
  for (let i = 0; i < blob.size; i += step) {
    hash.update(new Uint8Array(await blob.slice(i, i + step).arrayBuffer()));
  }
  return Array.from(hash.digest(), (b) => b.toString(16).padStart(2, "0")).join(
    "",
  );
}
async function upload() {
  if (!files.value.length) return toast(tr("請選擇模型檔案"));
  busy.value = true;
  pause = false;
  progress.value = 0;
  try {
    const d = active.value
      ? await api("/drafts/" + active.value)
      : await api("/drafts", {
          name: name.value,
          tag: tag.value,
          card: card.value,
          place: place.value,
          files: files.value.map((f) => ({ path: path(f), size: f.size })),
        });
    active.value = d.id;
    const endpoint = "/drafts/" + d.id;
    const byPath = new Map(files.value.map((f) => [path(f), f]));
    if (
      d.plan.length !== files.value.length ||
      d.plan.some((x) => byPath.get(x.path)?.size !== x.size)
    )
      throw Error(tr("請選擇與原始清單相同的檔案"));
    for (const [idx, spec] of d.plan.entries()) {
      const file = byPath.get(spec.path);
      for (
        let start = 0, part = 0;
        start < file.size;
        start += d.chunk, part++
      ) {
        if (pause) {
          message.value = tr("已暫停，進度已保留");
          return;
        }
        message.value = tr("校驗與傳送 ") + spec.path;
        const blob = file.slice(start, start + d.chunk);
        const sha = await chunkHash(blob);
        if (d.received[idx + "-" + part] !== sha)
          await api(
            endpoint + "/" + idx + "/" + part + "?sha=" + sha,
            blob,
            "PUT",
            true,
          );
        progress.value += blob.size;
      }
    }
    await api(endpoint + "/finish", {});
    toast(tr("已送出檔案檢查"));
    go("/jobs");
  } catch (e) {
    message.value = e.message;
    await run(async () => (drafts.value = await api("/drafts")));
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="row titleRow">
    <h1>{{ from ? tr("建立新版本") : tr("上傳模型") }}</h1>
    <span class="pill row"><LockKeyhole />{{ tr("預設私有") }}</span>
  </div>
  <div class="columns">
    <form class="panel stack" @submit.prevent="upload">
      <fieldset class="grid2" :disabled="busy || !!active">
        <label
          >{{ tr("模型名稱")
          }}<input
            required
            v-model.trim="name"
            :readonly="!!from"
            placeholder="my-model"
        /></label>
        <label
          >{{ tr("版本")
          }}<input required v-model.trim="tag" placeholder="v1.1"
        /></label>
        <label
          >{{ tr("模型格式")
          }}<select v-model="card.format">
            <option>Safetensors</option>
            <option>GGUF</option>
            <option>LoRA</option>
          </select></label
        >
        <label
          >{{ tr("儲存位置")
          }}<select
            v-model="place"
            required
            :disabled="!!from || !disk.options"
          >
            <PlaceOptions :disk="disk" /></select
        ></label>
        <label
          >{{ tr("任務類型")
          }}<input required v-model.trim="card.task" /></label
        ><label
          >{{ tr("語言") }}<input required v-model.trim="card.language"
        /></label>
        <label
          >{{ tr("授權條款")
          }}<input
            required
            v-model.trim="card.license"
            :placeholder="tr('例如 MIT 或自訂授權')" /></label
        ><label
          >{{ tr("標籤")
          }}<input v-model="card.tags" :placeholder="tr('以逗號分隔')"
        /></label>
        <label class="wide"
          >{{ tr("模型卡 · Markdown")
          }}<textarea
            rows="5"
            required
            v-model.trim="card.readme"
            :placeholder="tr('第一行將顯示在探索頁。請說明用途、用法與限制。')"
          ></textarea>
        </label>
        <details class="wide">
          <summary>{{ tr("來源、硬體與版本資訊") }}</summary>
          <div class="grid2">
            <label
              v-for="[key, title] in [
                ['base', tr('基底模型名稱或版本 ID')],
                ['relation', tr('衍生關係')],
                ['quant', tr('量化方式')],
                ['hardware', tr('硬體需求')],
                ['benchmark', tr('評測結果')],
                ['notes', tr('版本說明')],
              ]"
              >{{ title }}<input v-model.trim="card[key]"
            /></label>
          </div>
        </details>
      </fieldset>
      <div
        class="drop stack"
        @dragover.prevent
        @drop.prevent="!busy && choose($event.dataTransfer.files)"
      >
        <UploadCloud /><b>{{ tr("拖放多個檔案至此，或選取完整目錄") }}</b>
        <div class="row">
          <label class="outline"
            ><FilePlus />{{ tr("選取檔案")
            }}<input
              hidden
              :disabled="busy"
              type="file"
              multiple
              @change="choose($event.target.files)"
          /></label>
          <label class="outline"
            ><Folder />{{ tr("選取目錄")
            }}<input
              hidden
              :disabled="busy"
              type="file"
              webkitdirectory
              multiple
              @change="choose($event.target.files)"
          /></label>
        </div>
        <small>{{ tr("64 MiB 分段續傳 · 預設單檔上限 50 GiB") }}</small>
      </div>
      <details v-if="files.length">
        <summary>
          {{ files.length }} {{ tr("個檔案 ·") }} {{ size(total) }}
        </summary>
        <div v-for="f in files" class="line">
          {{ path(f) }}<small class="push">{{ size(f.size) }}</small>
        </div>
      </details>
      <div v-if="message" role="status">{{ message }}</div>
      <progress class="full" v-if="total" :max="total" :value="progress" />
      <button class="primary" v-if="!busy">
        {{ active ? tr("繼續上傳") : tr("上傳並檢查檔案") }}</button><button
        v-else
        type="button"
        @click="pause = true"
      >
        <Pause />{{ tr("暫停 ·") }} {{ Math.round((progress * 100) / total) }}%
      </button>
    </form>
    <div class="stack">
      <section class="panel stack">
        <h3>{{ tr("上傳草稿") }}</h3>
        <p v-if="!drafts.length">
          {{ tr("尚無草稿。中斷後可回到這裡續傳。") }}
        </p>
        <div class="lineBlock" v-for="d in drafts">
          <b>{{ d.name }} · {{ d.tag }}</b>
          <details>
            <summary>{{ d.plan.length }} {{ tr("個檔案") }}</summary>
            <div v-for="x in d.plan">{{ x.path }}</div>
          </details>
          <p class="danger">{{ tr(d.error) }}</p>
          <div class="row" v-if="d.stage === 'upload' && !busy">
            <button class="link" @click="resume(d)">
              {{ tr("續傳") }}</button><button
              class="icon push"
              @click="discard(d)"
            >
              <Trash />
            </button>
          </div>
          <a v-else href="#/jobs">{{ tr("查看進度") }}</a>
        </div>
      </section>
      <section class="panel stack">
        <h3>{{ tr("上傳前確認") }}</h3>
        <p>
          {{ tr("Safetensors 需附 config.json 和完整權重。訓練需要分詞器。") }}
        </p>
        <p>
          {{
            tr(
              "LoRA 需附 adapter_config.json 和 adapter_model.safetensors。合併時會核對指定的基底版本 ID。",
            )
          }}
        </p>
        <p>
          {{
            tr(
              "同名模型沿用原有儲存位置。檔案檢查通過後，只有你能看到新版，可在模型頁選擇公開。",
            )
          }}
        </p>
      </section>
    </div>
  </div>
</template>
