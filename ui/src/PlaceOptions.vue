<script setup>
import { tr } from "./i18n";
defineProps({ disk: Object, except: String });
</script>
<template>
  <option
    v-for="x in disk?.options?.filter((x) => x.id !== except)"
    :key="x.id"
    :value="x.id"
    :disabled="!x.online"
  >
    {{ ["nas", "local"].includes(x.id) ? tr(x.label) : x.label
    }}{{ x.id === disk.default ? tr(" · 預設") : ""
    }}{{ x.online ? "" : tr("（未連線）") }}
  </option>
</template>
