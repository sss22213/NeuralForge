<script setup>
import { computed, ref, watch } from "vue";
import {
  SlidersHorizontal,
  RotateCcw,
  X,
  Check,
  Search,
} from "lucide-vue-next";
import { tr } from "./i18n";
import { me, kinds, toast } from "./lib";
import { groups, labels } from "./taskFields";
import TaskField from "./TaskField.vue";
const props = defineProps({
  kind: String,
  config: Object,
  version: Object,
  history: Array,
  local: Object,
  remote: Boolean,
  initial: Object,
});
const emit = defineEmits(["build", "remote"]);
const kind = props.kind,
  fields = props.config.fields[kind];
const masterOnly =
  "modifier low_vram_moe thinking_direction direction_scope max_weight_limit whiten_direction whitening_shrinkage refusal_limit kl_limit seed_source seed_trials".split(
    " ",
  );
const methods =
  "orthogonalize_direction row_normalization lora_rank thinking_direction direction_scope max_weight_limit whiten_direction whitening_shrinkage".split(
    " ",
  );
const advanced = ref(false),
  draft = ref({}),
  message = ref(""),
  search = ref(""),
  changed = ref(false);
const actions = computed(() =>
  props.history.filter(
    (j) =>
      j.kind === kind &&
      j.params.advanced &&
      Object.keys(j.params.advanced).length &&
      !j.params.reexport,
  ),
);
const presets = {
  "Qwen · FineTome": {
    model_family: "language",
    dataset: "mlabonne/FineTome-100k",
    dataset_format: "sharegpt",
    batch_size: 2,
    gradient_accumulation_steps: 4,
  },
  "Qwen · FABLE": {
    model_family: "language",
    dataset: "Crownelius/Complete-FABLE.5-traces-2M",
    dataset_format: "fable_trace",
    source_filter: "greghavens/fable-5-coding-and-debugging-traces",
    max_seq_length: 8192,
  },
  "Gemma · FineTome": {
    model_family: "multimodal",
    dataset: "mlabonne/FineTome-100k",
    dataset_format: "sharegpt",
    max_seq_length: 2048,
    assistant_only_loss: false,
  },
  "Qwen4 MoE": {
    max_samples: 0,
    max_seq_length: 16384,
    target_modules:
      "q_proj,k_proj,v_proj,o_proj,in_proj_qkv,in_proj_z,out_proj",
    learning_rate: 0.0001,
    warmup_steps: 100,
    max_steps: 0,
    save_steps: 250,
    lr_scheduler_type: "cosine",
    empty_think: "mask",
  },
};
function defaults(overrides = {}) {
  const o = {};
  for (const [key, s] of Object.entries(fields)) {
    const x = overrides[key] ?? s.default ?? "";
    o[key] = Array.isArray(x)
      ? key === "seed_trials"
        ? x.map((r) => JSON.stringify(r)).join("\n")
        : x.join(",")
      : x;
  }
  if (kind === "process") {
    o.max_weight_limit = overrides.max_weight_limit ?? 2;
    if (o.heretic_channel === "ara")
      o.orthogonalize_direction = overrides.orthogonalize_direction ?? false;
  }
  if (kind === "eval" && !props.version?.chat) o.backend = "hf";
  if (kind === "eval" && o.backend === "hf")
    o.quantization = overrides.quantization ?? "bnb_4bit";
  if (kind === "eval" && props.version?.card.format === "GGUF") {
    o.backend = "ollama";
    o.tasks = overrides.tasks || "gsm8k";
  }
  if (kind === "generate" && !props.version?.chat) o.api = "openai";
  if (kind === "generate" && !props.config.openai) o.api = "ollama";
  if (kind === "train" && props.local && !props.remote && !o.dataset) {
    o.dataset_format = props.local.format;
    o.text_field = props.local.text_field;
  }
  return o;
}
const initial = () => defaults(props.initial || {});
const form = ref(initial());
watch(
  () => props.remote,
  (value) => {
    if (!value) form.value.dataset = "";
  },
);
watch(
  () => props.local,
  (x) => {
    if (x && kind === "train") {
      form.value.dataset_format = x.format;
      form.value.text_field = x.text_field;
    }
  },
);
const brief = {
  train: "max_steps num_train_epochs lora_r learning_rate",
  process: "heretic_channel modifier n_trials n_startup_trials export_strategy",
  merge: "lora_alpha",
  eval: "backend tasks limit",
  import: "import_format quantize",
  generate: "api ollama_model samples mode",
  build: "",
};
function shown(k, o) {
  if (k === "dataset") return props.remote || !!o.dataset;
  if (kind === "import" && ["attach_projector", "include_mtp"].includes(k))
    return o.import_format !== "safetensors";
  if (kind === "train") {
    if (k === "num_train_epochs") return o.max_steps === 0;
    if (k === "text_field") return o.dataset_format === "text";
    if (k === "assistant_only_loss") return o.dataset_format !== "text";
  }
  if (kind === "process") {
    if (k === "trust_remote_code") return me.admin;
    if (masterOnly.includes(k) && o.heretic_channel !== "master") return false;
    if (k.startsWith("ara_modifier_"))
      return o.heretic_channel === "master" && o.modifier === "ara";
    if (["use_ara", "use_ara_lora", "use_piqa", "ara_lora_rank"].includes(k))
      return (
        o.heretic_channel === "ara" && (k !== "ara_lora_rank" || o.use_ara_lora)
      );
    if (
      o.heretic_channel === "master" &&
      o.modifier === "ara" &&
      methods.includes(k)
    )
      return false;
    if (k === "whitening_shrinkage") return o.whiten_direction;
    if (k === "seed_trials" && o.seed_source) return false;
  }
  if (kind === "generate" && k === "ollama_model") return o.api === "openai";
  if (kind === "eval") {
    if (k === "quantization") return o.backend === "hf";
    if (["num_concurrent", "max_retries"].includes(k))
      return o.backend === "ollama";
  }
  return true;
}
function choices(k, o) {
  if (k === "seed_source")
    return props.history
      .filter(
        (j) =>
          j.kind === "process" &&
          /^[a-f0-9]{12}$/.test(j.upstream) &&
          !j.params.reexport &&
          (j.params.advanced?.heretic_channel || "master") === "master" &&
          (j.params.advanced?.modifier || "abliteration") === o.modifier,
      )
      .map((j) => [j.upstream, (j.name || "") + " · " + j.upstream]);
  if (k === "export_strategy")
    return [
      ["merge", tr("完整模型")],
      ["adapter", "LoRA Adapter"],
    ];
  if (k === "backend")
    return [
      ...(props.version.card.format === "GGUF" ? [] : [["hf", "Hugging Face"]]),
      ...(props.version.chat ? [["ollama", "Ollama"]] : []),
    ];
  if (k === "api")
    return [
      ...(props.version.chat ? [["ollama", "Ollama"]] : []),
      ...(props.config.openai ? [["openai", "OpenAI · vLLM"]] : []),
    ];
  if (k === "quantize")
    return fields.quantize.anyOf[0].enum
      .filter(
        (v) =>
          o.import_format === "auto" ||
          v.startsWith("q") === (o.import_format === "gguf"),
      )
      .map((v) => [v, v]);
}
function update(o, k, value) {
  o[k] = value;
  if (k === "heretic_channel") o.orthogonalize_direction = value === "master";
  if (k === "backend")
    o.tasks = value === "hf" ? "hellaswag,arc_challenge" : "gsm8k";
  if (k === "import_format") {
    o.quantize = "";
    if (value === "safetensors") {
      o.attach_projector = false;
      o.include_mtp = false;
    }
  }
  if (k === "n_trials" && value !== "" && o.n_startup_trials > value)
    o.n_startup_trials = value;
  if (
    ["use_ara", "use_ara_lora", "low_vram_moe", "heretic_channel"].includes(k)
  ) {
    if (o.heretic_channel === "ara") {
      if (o.use_ara_lora) o.export_strategy = "adapter";
      else if (o.use_ara) {
        o.export_strategy = "merge";
        o.quantization = "none";
      }
    } else if (o.low_vram_moe) o.export_strategy = "adapter";
  }
  if (["modifier", "heretic_channel"].includes(k)) o.seed_source = "";
}
const quick = computed(() =>
  brief[kind].split(" ").filter((k) => k && shown(k, form.value)),
);
const list = computed(() => {
  const q = search.value.toLowerCase().trim(),
    o = draft.value,
    baseline = defaults();
  return Object.entries(groups[kind])
    .map(([title, keys]) => [
      title,
      keys.filter(
        (k) =>
          shown(k, o) &&
          (!changed.value || baseline[k] !== o[k]) &&
          [k, tr(labels[k]), tr(title)].some((t) =>
            t.toLowerCase().includes(q),
          ),
      ),
    ])
    .filter(([, keys]) => keys.length);
});
function open() {
  draft.value = { ...form.value };
  search.value = message.value = "";
  changed.value = false;
  advanced.value = true;
}
function applyPrevious(event) {
  const key = event.target.value;
  if (!key) return;
  const preset = presets[key],
    saved = preset || actions.value.find((j) => j.id === key).params.advanced;
  const preserve =
    key === "Qwen4 MoE"
      ? Object.fromEntries(
          [
            "dataset",
            "dataset_format",
            "dataset_config",
            "dataset_split",
            "source_filter",
            "text_field",
          ].map((k) => [k, draft.value[k]]),
        )
      : {};
  draft.value = defaults({ ...preserve, ...saved });
  event.target.value = "";
  search.value = message.value = "";
  changed.value = false;
}
function seeds(raw) {
  try {
    return raw
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean)
      .map((line) => {
        if (line.startsWith("{")) return JSON.parse(line);
        const pairs = new Map();
        for (const part of line.split(",")) {
          const pos = part.indexOf("="),
            key = part.slice(0, pos).trim(),
            val = part.slice(pos + 1).trim();
          if (pos < 1 || !val || pairs.has(key)) throw Error();
          pairs.set(
            key,
            Number.isFinite(Number(val))
              ? Number(val)
              : val.replace(/^["']|["']$/g, ""),
          );
        }
        return Object.fromEntries(pairs);
      });
  } catch {
    throw Error(tr("起始參數格式不符"));
  }
}
function serialize(o = form.value) {
  const result = {};
  for (const [key, s] of Object.entries(fields)) {
    if (!shown(key, o)) continue;
    const f = s.anyOf?.[0] || s;
    let value = o[key];
    if (key === "dataset" && !props.remote && !advanced.value) continue;
    if (key === "target_modules")
      value = value
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean);
    if (key === "seed_trials") value = seeds(value);
    if (value === "" && s.anyOf) value = null;
    if (
      value !== null &&
      ((["integer", "number"].includes(f.type) &&
        (!Number.isFinite(value) ||
          (f.type === "integer" && !Number.isInteger(value)) ||
          value < f.minimum ||
          value > f.maximum ||
          value <= f.exclusiveMinimum ||
          value >= f.exclusiveMaximum)) ||
        value.length < f.minLength ||
        value.length < f.minItems ||
        value.length > f.maxItems ||
        value.length > f.maxLength ||
        (f.pattern && !new RegExp(f.pattern).test(value)))
    )
      throw Error(tr("參數設定不符") + " · " + key);
    result[key] = value;
  }
  if (kind === "process") {
    if (o.n_startup_trials > o.n_trials)
      throw Error(tr("試驗次數須大於或等於初始試驗次數。"));
    if (
      o.heretic_channel === "ara" &&
      (o.use_ara_lora
        ? o.export_strategy !== "adapter"
        : o.use_ara &&
          (o.export_strategy !== "merge" || o.quantization !== "none"))
    )
      throw Error(
        "ARA · " + tr("參數設定不符") + " · export_strategy / quantization",
      );
    if (
      o.heretic_channel === "master" &&
      o.low_vram_moe &&
      o.export_strategy !== "adapter"
    )
      throw Error("low_vram_moe → LoRA Adapter");
  }
  return result;
}
function commit() {
  try {
    serialize(draft.value);
    form.value = { ...draft.value };
    if (form.value.dataset) emit("remote");
    advanced.value = false;
  } catch (e) {
    message.value = e.message;
  }
}
function build() {
  try {
    emit("build", serialize());
  } catch (e) {
    toast(e.message);
  }
}
defineExpose({ serialize });
</script>
<template>
  <div class="stack taskOptions">
    <TaskField
      v-if="remote"
      name="dataset"
      :schema="fields.dataset"
      v-model="form.dataset"
      compact
    />
    <TaskField
      v-for="key in quick"
      :key="key"
      :name="key"
      :schema="fields[key]"
      :choices="choices(key, form)"
      :model-value="form[key]"
      @update:model-value="update(form, key, $event)"
      compact
    />
    <small v-if="kind === 'merge'">{{ tr("使用原始 Alpha 時請留空。") }}</small>
    <button type="button" class="outline" @click="open">
      <SlidersHorizontal />{{ tr("進階參數") }} ·
      {{
        kind === "train" || kind === "generate" || kind === "build"
          ? 6003
          : 8000
      }}
    </button>
    <button
      type="button"
      v-if="kind === 'build'"
      class="outline"
      @click="build"
    >
      {{ tr("確認樣本並組建訓練資料") }}
    </button>
  </div>
  <Teleport to="body">
    <div
      v-if="advanced"
      class="overlay optionsOverlay"
      @mousedown.self="advanced = false"
      @keydown.esc="advanced = false"
    >
      <form
        class="dialog optionsDialog"
        role="dialog"
        aria-modal="true"
        @submit.prevent="commit"
        novalidate
      >
        <header class="stack">
          <div class="row">
            <h2>{{ tr(kinds[kind]) }} · {{ tr("進階參數") }}</h2>
            <button
              type="button"
              class="icon push"
              @click="advanced = false"
              :aria-label="tr('關閉')"
            >
              <X />
            </button>
          </div>
          <div class="row wrapRow tools">
            <label class="find"
              ><Search /><input
                type="search"
                :placeholder="tr('搜尋參數名稱')"
                v-model="search"
            /></label>
            <select
              v-if="kind === 'train' || actions.length"
              @change="applyPrevious"
              :aria-label="tr('先前任務')"
            >
              <option value="">
                {{ tr(kind === "train" ? "訓練範本" : "先前任務") }}
              </option>
              <option
                v-if="kind === 'train'"
                v-for="(_, label) in presets"
                :value="label"
              >
                {{ label }}
              </option>
              <option v-for="j in actions" :value="j.id">
                {{ j.name }} · {{ j.id.slice(0, 8) }}
              </option>
            </select>
          </div>
          <label class="choice"
            ><input type="checkbox" v-model="changed" />{{
              tr("顯示已修改的參數")
            }}</label
          >
        </header>
        <div class="groups">
          <section v-for="[title, fieldsInGroup] in list" :key="title">
            <h3>{{ tr(title) }}</h3>
            <div class="fields">
              <TaskField
                v-for="key in fieldsInGroup"
                :key="key"
                :name="key"
                :schema="fields[key]"
                :model-value="draft[key]"
                @update:model-value="update(draft, key, $event)"
                :choices="choices(key, draft)"
              />
            </div>
          </section>
          <p v-if="!list.length">{{ tr("沒有符合的參數") }}</p>
        </div>
        <div class="bottom">
          <p class="danger" role="alert" v-if="message">{{ message }}</p>
          <div class="row wrapRow">
            <button
              class="link"
              type="button"
              @click="
                draft = initial();
                message = search = '';
                changed = false;
              "
            >
              <RotateCcw />{{ tr("恢復預設") }}
            </button>
            <small v-if="kind === 'train'"
              >{{ tr("有效批次大小") }} ·
              {{ draft.batch_size * draft.gradient_accumulation_steps }}</small
            >
            <button class="primary push" type="submit">
              <Check />{{ tr("套用設定") }}
            </button>
          </div>
        </div>
      </form>
    </div>
  </Teleport>
</template>
<style scoped>
.optionsDialog {
  width: min(850px, 100%);
  padding: 0;
  display: flex;
  flex-direction: column;
  max-height: 92dvh;
  overflow: hidden;
}
header,
.bottom,
.groups {
  padding: 18px 24px;
}
header {
  gap: 12px;
  border-bottom: 1px solid var(--line);
}
.find {
  flex: 1;
  position: relative;
  min-width: min(220px, 100%);
}
.find svg {
  position: absolute;
  left: 12px;
  top: 13px;
  color: var(--muted);
}
.find input[type="search"] {
  margin: 0;
  padding-left: 40px;
}
.tools select {
  width: min(270px, 100%);
}
.groups {
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
}
.groups section + section {
  margin-top: 24px;
  border-top: 1px solid var(--line);
  padding-top: 20px;
}
.groups h3 {
  margin-bottom: 16px;
  color: var(--teal);
}
.fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px 22px;
}
.bottom {
  border-top: 1px solid var(--line);
}
.bottom p {
  margin-bottom: 8px;
}
@media (max-width: 600px) {
  .fields {
    grid-template-columns: 1fr;
  }
  header,
  .bottom,
  .groups {
    padding: 12px 16px;
  }
  .optionsDialog h2 {
    font-size: 17px;
  }
  .tools select {
    width: 100%;
  }
  .bottom small {
    display: none;
  }
  .tools {
    gap: 6px;
  }
}
</style>
