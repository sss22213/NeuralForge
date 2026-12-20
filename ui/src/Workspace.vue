<script setup>
import { tr, sourceStatus } from "./i18n";
import TaskOptions from "./TaskOptions.vue";
import PlaceOptions from "./PlaceOptions.vue";
import { ref, computed, onMounted, onUnmounted, watch } from "vue";
import {
  Play,
  Database,
  Download,
  RefreshCw,
  Workflow,
  ChevronRight,
} from "lucide-vue-next";
import {
  api,
  route,
  params,
  run,
  me,
  toast,
  go,
  age,
  phases,
  kinds,
  ollamaActions,
  canImport,
  size,
} from "./lib";
const dataPage = route()[0] === "data",
  vid = params().vid,
  v = ref(),
  rows = ref([]),
  datasets = ref([]),
  disk = ref({}),
  busy = ref(false),
  file = ref(),
  title = ref(""),
  active = ref(null);
const config = ref(),
  editor = ref(),
  bases = ref([]),
  remote = ref(false),
  format = ref("messages"),
  textField = ref("text");
const options = ref([]),
  form = ref({
    kind: "",
    vid,
    dataset: "",
    target: "local",
    prompt: "",
  });
let timer,
  stream,
  closed = false;
let loading,
  streamTimer,
  nextScanCheck = 0;
async function refreshScans() {
  if (!v.value || Date.now() < nextScanCheck) return;
  nextScanCheck = Date.now() + 12000;
  const pending = (state) => ["pending", "checking", "waiting"].includes(state);
  if (pending(v.value.source_state)) v.value = await api("/v/" + vid);
  if (bases.value.some((b) => pending(b.state)))
    bases.value = await api("/merge-bases");
}
function reload() {
  return (loading ??= fetchJobs().finally(() => (loading = null)));
}
function stopStream() {
  clearTimeout(streamTimer);
  stream?.close();
  stream = null;
}
async function fetchJobs() {
  rows.value = await api("/jobs");
  await refreshScans();
  const j = rows.value.find((x) => x.kind === "chat" && x.phase === "running");
  if (!j || (stream && !stream.url.endsWith("/" + j.id + "/stream")))
    stopStream();
  if (j && !stream && !closed) {
    stream = new EventSource("/api/jobs/" + j.id + "/stream");
    const arm = () => {
      clearTimeout(streamTimer);
      streamTimer = setTimeout(stopStream, 15000);
    };
    arm();
    stream.onmessage = (e) => {
      arm();
      const r = rows.value.find((x) => x.id === j.id);
      if (r) Object.assign(r, JSON.parse(e.data));
    };
    stream.onerror = stopStream;
  }
}
onMounted(() =>
  run(async () => {
    [config.value, datasets.value] = await Promise.all([
      api("/job-options"),
      api("/datasets"),
    ]);
    if (dataPage || closed) return;
    await run(reload);
    if (closed) return;
    timer = setInterval(() => {
      if (!document.hidden) run(reload);
    }, 2400);
    if (!vid) return;
    const x = (v.value = await api("/v/" + vid));
    if (x.chat) options.value.push("chat");
    if (x.chat) options.value.push("generate");
    if (x.chat && x.card.format === "GGUF") options.value.push("eval");
    if (canImport(x)) {
      if (x.card.format === "Safetensors")
        options.value.push("train", "process", "eval");
      if (!x.chat && x.owner === me.name) options.value.push("import");
      if (!x.chat && config.value.openai) options.value.push("generate");
    }
    if (
      x.card.format === "LoRA" &&
      (x.card.baseTitle ||
        (x.owner === me.name && !x.published && x.source_state && !x.card.base))
    ) {
      options.value.push("merge");
      form.value.base = x.card.base || "";
      if (!x.card.baseTitle) bases.value = await api("/merge-bases");
    }
    if (x.chat && x.owner === me.name && me.judge)
      options.value.push("behavior");
    form.value.kind = options.value.includes(params().kind)
      ? params().kind
      : options.value[0] || "";
    disk.value = await api("/storage");
    form.value.target = disk.value.default;
  }),
);
onUnmounted(() => {
  closed = true;
  stopStream();
  clearInterval(timer);
});
function perform(fn) {
  if (!busy.value)
    run(async () => {
      busy.value = true;
      try {
        await fn();
      } finally {
        busy.value = false;
      }
    });
}
function send(input) {
  perform(async () => {
    const body = { ...input };
    if (input === form.value && editor.value) {
      body.advanced = editor.value.serialize();
      if (remote.value && !body.advanced.dataset)
        throw Error(tr("請使用指定格式的資料集。"));
    }
    if (body.kind === "merge" && !v.value.card.baseTitle) {
      if (!confirm(tr("確認選擇的是原始底模？送出時會儲存底模關聯。"))) return;
      body.bind_base = true;
    }
    const id = await api("/jobs", body);
    if (body.bind_base) v.value = await api("/v/" + vid);
    active.value = id;
    form.value.prompt = "";
    await reload();
    toast(tr("已加入佇列"));
  });
}
const trials = ref({}),
  selected = ref({});
function exportTrials(j) {
  perform(async () => {
    if (!trials.value[j.id]) {
      const options = await api("/jobs/" + j.id + "/trials");
      if (!options.length) throw Error(tr("無可匯出的試驗"));
      selected.value[j.id] = [];
      trials.value[j.id] = options;
      return;
    }
    if (!selected.value[j.id].length) throw Error(tr("請先選擇試驗"));
    await api("/jobs/" + j.id + "/reexport", {
      front_indices: selected.value[j.id],
    });
    delete trials.value[j.id];
    await reload();
    toast(tr("已加入佇列"));
  });
}
function control(j, op) {
  perform(async () => {
    await api("/jobs/" + j.id + "/" + op, {});
    await reload();
  });
}
function upload() {
  perform(async () => {
    await api(
      "/datasets?" +
        new URLSearchParams({
          title: title.value || file.value.name,
          fmt: format.value,
          text_field: textField.value,
        }),
      file.value,
      "POST",
      true,
    );
    datasets.value = await api("/datasets");
    title.value = "";
    toast(tr("已加入訓練資料"));
  });
}
const k = computed(() => form.value.kind);
const local = computed(() =>
  datasets.value.find((d) => d.id === form.value.dataset),
);
watch(k, () => {
  remote.value = false;
  form.value.dataset = "";
});
watch(remote, () => {
  form.value.dataset = "";
});
function displayParams(j) {
  const p = j.params;
  if (j.kind === "ingest") return { ...p, files: p.files.map((f) => f.path) };
  if (!Object.keys(p.advanced || {}).length) return p;
  const keys = [
    "kind",
    "vid",
    "dataset",
    "target",
    "source",
    "base",
    "reexport",
    "advanced",
  ];
  return Object.fromEntries(keys.filter((k) => p[k]).map((k) => [k, p[k]]));
}
function buildDefaults(j) {
  const d = j.params.advanced || {};
  return Object.fromEntries(
    ["split", "min_think_chars", "max_think_chars", "min_content_chars"]
      .filter((x) => x in d)
      .map((x) => [x, d[x]]),
  );
}
</script>
<template>
  <template v-if="dataPage"
    ><h1 class="titleRow">{{ tr("訓練資料") }}</h1>
    <div class="columns">
      <section class="panel">
        <h2>{{ tr("私人資料集") }}</h2>
        <p v-if="!datasets.length">{{ tr("尚未加入資料集。") }}</p>
        <div class="line" v-for="d in datasets">
          <Database />
          <div class="grow">
            <b>{{ d.title }}</b>
            <div>
              <small
                >{{ d.origin ? tr("生成") : tr("上傳") }} · {{ d.format }} ·
                {{ d.nrows }} {{ tr("筆 ·") }} {{ age(d.created) }}</small
              >
            </div>
          </div>
          <a class="outline" :href="'/api/datasets/' + d.id"><Download /></a>
        </div>
      </section>
      <form class="panel stack" @submit.prevent="upload">
        <h3>{{ tr("新增資料集") }}</h3>
        <label
          >{{ tr("資料集名稱")
          }}<input
            v-model.trim="title"
            :placeholder="tr('預設使用檔名')" /></label
        ><label
          >{{ tr("JSONL 檔案 · 最大 128 MiB")
          }}<input required type="file" @change="file = $event.target.files[0]"
        /></label>
        <p v-if="format !== 'messages'">
          {{ tr("上傳時，每行須為符合所選格式的 JSON 物件。") }}
        </p>
        <p v-else>{{ tr("每行一筆對話，例如") }}</p>
        <pre v-if="format === 'messages'">{{
          tr(
            '{"messages":[{"role":"user","content":"早安"},{"role":"assistant","content":"早安，你好！"}]}',
          )
        }}</pre>
        <button :disabled="busy" class="primary">{{ tr("加入資料") }}</button>
      </form>
    </div></template
  >
  <template v-else>
    <div class="row titleRow">
      <h1>{{ tr("任務中心") }}</h1>
      <button class="outline push" @click="run(reload)">
        <RefreshCw />{{ tr("更新") }}
      </button>
    </div>
    <div class="columns">
      <div class="stack">
        <section v-if="!rows.length" class="empty panel">
          <Workflow />
          <h2>{{ tr("目前沒有任務") }}</h2>
          <a href="#/">{{ tr("選擇模型") }}</a>
        </section>
        <section v-for="j in rows" :key="j.id" class="panel stack">
          <div class="row wrapRow">
            <h3>
              {{ tr(kinds[j.kind])
              }}<template v-if="j.kind === 'ollama'">
                · {{ tr(ollamaActions[j.params.action]) }}</template
              >
            </h3>
            <span
              class="pill"
              :class="{
                task: j.phase === 'done',
                danger: j.phase === 'failed',
              }"
              >{{
                j.kind === "relocate" && j.phase === "saving"
                  ? tr("搬移中")
                  : tr(phases[j.phase])
              }}</span><small class="push">{{ age(j.created) }}</small>
          </div>
          <div class="row wrapRow">
            <a v-if="j.name" :href="'#/v/' + j.vid"
              >{{ j.name }} · {{ j.tag }}</a
            ><span v-else>{{ j.params.title }}</span
            ><small
              >#{{ j.id.slice(0, 8) }} {{ tr("· 第") }} {{ j.attempt }}
              {{ tr("次") }}</small
            >
            <a
              class="link push"
              v-if="j.result.vid"
              :href="'#/v/' + j.result.vid"
              >{{ tr("查看模型") }} <ChevronRight
            /></a>
            <a v-if="j.result.dataset" class="link push" href="#/data">{{
              tr("查看資料集")
            }}</a>
          </div>
          <a
            v-if="me.admin && ['ollama', 'import'].includes(j.kind)"
            href="#/admin/ollama"
            >Ollama · {{ tr("模型管理") }}</a
          >
          <template v-if="j.phase === 'ollama_running' && j.result.total">
            <progress
              class="full"
              :value="j.result.transferred || 0"
              :max="j.result.total"
            />
            <small
              ><template v-if="j.params.action === 'pull'"
                >{{ tr("目前分層") }} · </template
              >{{ size(j.result.transferred || 0) }} /
              {{ size(j.result.total) }}</small
            >
          </template>
          <template v-if="j.kind === 'relocate'">
            <small
              >{{ tr(j.params.sourceLabel) }} → {{ tr(j.params.targetLabel) }} /
              {{ j.params.folder }}</small
            >
            <template v-if="j.phase === 'saving'">
              <progress
                class="full"
                :value="j.result.transferred || 0"
                :max="j.params.total"
              />
              <small>{{
                j.result.transferred === j.params.total
                  ? tr("校驗檔案中")
                  : size(j.result.transferred || 0) +
                    " / " +
                    size(j.params.total)
              }}</small>
            </template>
            <p v-if="j.result.cleanup_skipped" class="danger">
              {{ tr("模型已搬移，部分原檔未移除，請檢查舊位置。") }}
            </p>
            <small v-else-if="j.phase === 'done'">{{
              tr(j.result.retained ? "已保留原檔" : "已移除原始模型檔案")
            }}</small>
            <a v-else-if="j.phase === 'failed'" href="#/admin">{{
              tr("回到來源設定")
            }}</a>
          </template>
          <template v-if="j.kind === 'ingest'">
            <small
              >{{ j.params.sourceLabel }}
              {{
                j.params.commit ? " · " + j.params.commit.slice(0, 12) : ""
              }}</small
            >
            <template v-if="['waiting', 'saving'].includes(j.phase)">
              <progress
                class="full"
                :value="j.result.transferred || 0"
                :max="j.params.total"
              ></progress>
              <div class="row wrapRow">
                <small>{{
                  j.result.transferred === j.params.total
                    ? tr("檔案掃描與回存中")
                    : size(j.result.transferred || 0) +
                      " / " +
                      size(j.params.total)
                }}</small><button
                  class="link push"
                  :disabled="j.cancel"
                  @click="control(j, 'cancel')"
                >
                  {{ j.cancel ? tr("取消中") : tr("停止匯入") }}
                </button>
              </div>
            </template>
            <a
              v-if="j.phase === 'failed' || j.phase === 'cancelled'"
              href="#/admin"
              >{{ tr("回到來源設定") }}</a
            >
          </template>
          <div
            v-if="
              j.kind === 'process' && j.phase === 'done' && !j.params.reexport
            "
            class="stack"
          >
            <label v-for="t in trials[j.id]" :key="t.index" class="choice"
              ><input
                type="checkbox"
                v-model="selected[j.id]"
                :value="t.index"
                :disabled="
                  selected[j.id].length >= 20 &&
                  !selected[j.id].includes(t.index)
                "
              />Trial {{ t.trial }} · KL {{ t.kl }} · {{ tr("拒答") }}
              {{ t.refusals }}</label
            >
            <button class="outline" :disabled="busy" @click="exportTrials(j)">
              {{ tr("重新匯出試驗") }}
              {{ trials[j.id] ? selected[j.id].length + "/20" : "" }}
            </button>
          </div>
          <small v-if="j.params.reexport"
            >Trial {{ j.params.reexport.trial }}</small
          >
          <p v-if="j.error" class="danger">{{ tr(j.error) }}</p>
          <div v-if="j.kind == 'chat'" class="stack">
            <blockquote>{{ j.params.prompt }}</blockquote>
            <div class="pre">{{ j.result.text }}</div>
          </div>
          <div v-if="j.result.tested" class="pre">
            {{ tr("測試進度") }}
            {{ typeof j.result.tested == "number" ? j.result.tested : 60 }} / 60
          </div>
          <pre v-if="j.kind == 'eval' && j.phase == 'done'">{{ j.result }}</pre>
          <template v-if="j.result.sample"
            ><details>
              <summary>
                {{ tr("預覽生成內容 ·") }} {{ j.result.rows }} {{ tr("筆") }}
              </summary>
              <pre>{{ j.result.sample.join("\n") }}</pre>
            </details>
            <TaskOptions
              kind="build"
              :config="config"
              :history="rows"
              :initial="buildDefaults(j)"
              @build="
                (advanced) =>
                  send({ kind: 'build', vid: j.vid, source: j.id, advanced })
              "
          /></template>
          <details>
            <summary>{{ tr("參數與日誌") }}</summary>
            <pre>{{ displayParams(j) }}</pre>
            <pre v-if="j.log">{{ j.log }}</pre>
          </details>
          <div
            class="row"
            v-if="
              !['done', 'saving', 'unknown', 'dispatching'].includes(j.phase)
            "
          >
            <a
              class="link"
              v-if="j.phase === 'failed' && j.kind === 'store'"
              href="#/upload"
              >{{ tr("處理上傳草稿") }}</a
            >
            <button
              class="link"
              v-else-if="
                j.phase === 'waiting' ||
                (['failed', 'cancelled'].includes(j.phase) &&
                  ![
                    'store',
                    'move',
                    'restore',
                    'ingest',
                    'relocate',
                    'ollama',
                  ].includes(j.kind) &&
                  !(j.params.reexport && !j.upstream) &&
                  !(j.kind === 'process' && j.phase === 'cancelled'))
              "
              @click="control(j, 'retry')"
            >
              {{ j.phase === "waiting" ? tr("重試回存") : tr("重試") }}
            </button>
            <button
              v-else-if="
                j.phase === 'ollama_queue' ||
                (j.phase === 'ollama_running' && j.params.action === 'pull') ||
                ([
                  'queued',
                  'ready',
                  'preparing',
                  'offline',
                  'running',
                ].includes(j.phase) &&
                  !(
                    j.phase === 'running' &&
                    ['import', 'merge'].includes(j.kind)
                  ))
              "
              class="link"
              :disabled="j.cancel"
              @click="control(j, 'cancel')"
            >
              {{ j.cancel ? tr("取消中") : tr("取消任務") }}
            </button>
          </div>
        </section>
      </div>
      <section class="panel stack createJob">
        <h2>{{ tr("新增任務") }}</h2>
        <p v-if="!me.gpu">{{ tr("管理員尚未啟用 GPU 派工。") }}</p>
        <template v-if="v"
          ><a :href="'#/v/' + vid">{{ v.name }} · {{ v.tag }}</a>
          <p v-if="v.source_state && v.source_state !== 'ready'">
            {{ sourceStatus(v.source_state) }} ·
            {{ tr("來源離線或尚未通過檔案掃描") }}
          </p>
          <form
            v-if="options.length"
            class="stack"
            @submit.prevent="send(form)"
          >
            <label
              >{{ tr("任務類型")
              }}<select v-model="form.kind">
                <option v-for="key in options" :value="key">
                  {{ tr(kinds[key]) }}
                </option>
              </select></label
            >
            <template v-if="['train', 'generate'].includes(k)">
              <label
                >{{ tr("訓練資料") }}
                <select v-model="remote">
                  <option :value="false">{{ tr("站內資料集") }}</option>
                  <option :value="true">Hugging Face</option>
                </select></label
              >
              <template v-if="!remote"
                ><select
                  v-model="form.dataset"
                  required
                  :aria-label="tr('選取資料集')"
                >
                  <option value="">{{ tr("選取資料集") }}</option>
                  <option
                    v-for="d in datasets.filter(
                      (d) => k === 'train' || d.format === 'messages',
                    )"
                    :value="d.id"
                  >
                    {{ d.title }} · {{ d.format }} · {{ d.nrows }}
                  </option>
                </select>
                <a href="#/data">{{ tr("管理資料集") }}</a></template
              >
            </template>
            <TaskOptions
              v-if="
                config.fields[k] &&
                !(k === 'import' && v.card.format === 'GGUF')
              "
              :key="k"
              ref="editor"
              :kind="k"
              :version="v"
              :config="config"
              :history="rows"
              :local="local"
              :remote="remote"
              @remote="remote = true"
            />
            <label v-if="k === 'chat'"
              >{{ tr("提示詞")
              }}<textarea
                v-model.trim="form.prompt"
                rows="6"
                required
              ></textarea>
            </label>
            <label v-if="k === 'merge' && !v.card.baseTitle"
              >{{ tr("原始底模版本") }}
              <select v-model="form.base" required>
                <option value="">{{ tr("選取原始底模") }}</option>
                <option
                  v-for="b in bases"
                  :key="b.id"
                  :value="b.id"
                  :disabled="b.state !== 'ready'"
                >
                  {{ b.owner }}/{{ b.name }} · {{ b.tag }} ·
                  {{ sourceStatus(b.state) }}
                </option>
              </select>
              <small v-if="!bases.some((b) => b.state === 'ready')">{{
                tr("尚無已通過掃描的相容底模。")
              }}</small></label
            >
            <p v-else-if="k === 'merge'">
              {{ tr("基底 ·") }} {{ v.card.baseTitle }}
            </p>
            <label v-if="['train', 'process', 'merge'].includes(k)"
              >{{ tr("產物位置")
              }}<select v-model="form.target">
                <PlaceOptions :disk="disk" /></select
            ></label>
            <p v-if="k === 'behavior'">
              {{ tr("僅產生行為報告，不影響模型的使用。") }}
            </p>
            <button
              class="primary"
              :disabled="
                busy ||
                !me.gpu ||
                (v.source_state && v.source_state !== 'ready') ||
                (k === 'merge' && !form.base)
              "
            >
              <Play />{{ tr("加入佇列") }}
            </button>
          </form>
          <p v-else>
            {{
              tr(
                "此版本目前僅可下載。訓練需要完整 Safetensors 模型與分詞器，合併需要可存取的基底版本。",
              )
            }}
          </p></template
        >
        <p v-else>
          {{ tr("從模型頁選取「訓練與生成」，使用指定版本建立任務。") }}
        </p>
        <a href="#/" class="outline">{{ tr("探索其他模型") }}</a>
      </section>
    </div></template
  >
</template>
