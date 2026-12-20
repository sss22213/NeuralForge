<script setup>
import { computed } from "vue";
import { labels } from "./taskFields";
import { tr } from "./i18n";
const props = defineProps({
  name: String,
  schema: Object,
  choices: Array,
  compact: Boolean,
});
const value = defineModel();
const field = computed(() => props.schema.anyOf?.[0] || props.schema);
const numeric = computed(() =>
  ["number", "integer"].includes(field.value.type),
);
const options = computed(
  () => props.choices || field.value.enum?.map((x) => [x, x]),
);
const caption = computed(() => tr(labels[props.name]));
const placeholder = computed(
  () =>
    ({
      output_name: "experiment-1",
      target_modules: "q_proj,k_proj,v_proj,o_proj",
      seed_trials: "key=value, key=value",
      dataset: "organization/dataset",
      max_shard_size: "5GB",
    })[props.name] || (props.schema.anyOf ? tr("依預設值") : ""),
);
const tips = {
  trust_remote_code: "此選項可讓上游執行模型程式碼，僅適用於可信來源。",
  output_name: "輸出會自動加上任務 ID。",
  api: "伺服器位址和金鑰由管理員在 Compose 設定。",
};
</script>
<template>
  <label
    class="option"
    :class="{
      wide: [
        'modelfile',
        'system_prompt',
        'seed_trials',
        'target_modules',
        'tasks',
      ].includes(name),
    }"
  >
    <span class="row"
      ><input
        v-if="field.type === 'boolean'"
        type="checkbox"
        :name="name"
        v-model="value"
      />{{ caption }}</span
    >
    <small v-if="!compact">{{ name }}</small>
    <select v-if="options" :name="name" v-model="value">
      <option v-if="schema.anyOf" value="">{{ tr("依預設值") }}</option>
      <option v-for="[key, label] in options" :key="key" :value="key">
        {{ label }}
      </option>
    </select>
    <textarea
      v-else-if="['seed_trials', 'modelfile', 'system_prompt'].includes(name)"
      :rows="name === 'modelfile' ? 6 : 3"
      :name="name"
      v-model="value"
      :maxlength="field.maxLength"
      :placeholder="placeholder"
      spellcheck="false"
    />
    <input
      v-else-if="numeric"
      type="number"
      :name="name"
      v-model.number="value"
      :min="field.minimum ?? field.exclusiveMinimum"
      :max="field.maximum ?? field.exclusiveMaximum"
      :step="field.type === 'number' ? 'any' : 1"
      :placeholder="placeholder"
    />
    <input
      v-else-if="field.type !== 'boolean'"
      type="text"
      :name="name"
      v-model="value"
      :maxlength="field.maxLength"
      :placeholder="placeholder"
      autocomplete="off"
    />
    <small v-if="!compact && tips[name]">{{ tr(tips[name]) }}</small>
  </label>
</template>
<style scoped>
.option {
  display: block;
  overflow-wrap: anywhere;
}
.option small {
  font-weight: 400;
  display: block;
  margin-top: 3px;
}
.option .row {
  gap: 7px;
}
.wide {
  grid-column: 1/-1;
}
.option textarea {
  font: 13px/1.6 monospace;
}
</style>
