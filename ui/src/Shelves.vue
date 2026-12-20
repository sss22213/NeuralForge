<script setup>
import { tr } from "./i18n";
import { ref, onMounted } from "vue";
import { Trash, Plus, Bookmark } from "lucide-vue-next";
import { api, run, toast } from "./lib";
import Emblem from "./Emblem.vue";
const collections = ref([]),
  saved = ref([]),
  title = ref("");
async function load() {
  collections.value = await api("/collections");
  let items = [],
    page = 1;
  while (true) {
    const r = await api("/models?scope=saved&page=" + page++);
    items.push(...r.items);
    if (items.length >= r.total || !r.items.length) break;
  }
  saved.value = items;
}
onMounted(() => run(load));
function change(path, body, method = "PUT") {
  if (method === "DELETE" && !confirm(tr("確定移除？"))) return;
  run(async () => {
    await api("/collections" + path, body, method);
    title.value = "";
    await load();
    toast(tr("已更新合輯"));
  });
}
</script>
<template>
  <h1 class="titleRow">{{ tr("收藏合輯") }}</h1>
  <div class="columns">
    <section class="stack">
      <form @submit.prevent="change('', { title }, 'POST')" class="row panel">
        <input
          :placeholder="tr('新合輯名稱')"
          v-model.trim="title"
          required
        /><button class="primary"><Plus />{{ tr("建立合輯") }}</button>
      </form>
      <section v-for="c in collections" class="panel stack">
        <div class="row wrapRow">
          <input class="grow" v-model="c.title" /><label class="choice"
            ><input type="checkbox" v-model="c.shared" />{{ tr("公開") }}</label
          ><button class="outline" @click="change('/' + c.id, c)">
            {{ tr("儲存") }}</button
          ><button
            class="icon"
            :title="tr('刪除合輯')"
            @click="change('/' + c.id, undefined, 'DELETE')"
          >
            <Trash />
          </button>
        </div>
        <p v-if="!c.items.length">
          {{ tr("從模型頁選擇「合輯」即可加入模型。") }}
        </p>
        <div v-for="x in c.items" class="lineBlock stack">
          <a :href="'#/v/' + x.vid">{{ x.owner }} / {{ x.name }}</a>
          <div class="row">
            <input v-model="x.note" :placeholder="tr('備註')" /><input
              style="width: 76px"
              type="number"
              :title="tr('排序（小到大）')"
              v-model.number="x.position"
            /><button
              class="link"
              @click="change('/' + c.id + '/' + x.repo, x)"
            >
              {{ tr("儲存") }}</button
            ><button
              class="icon"
              @click="change('/' + c.id + '/' + x.repo, undefined, 'DELETE')"
            >
              <Trash />
            </button>
          </div>
        </div>
      </section>
    </section>
    <section class="panel">
      <h3 class="row"><Bookmark />{{ tr("我的收藏 ·") }} {{ saved.length }}</h3>
      <p v-if="!saved.length">
        {{ tr("在公開模型頁選取「收藏」，方便日後查看。") }}
      </p>
      <a class="line" v-for="x in saved" :href="'#/v/' + x.id"
        ><Emblem :name="x.name" />{{ x.name }}</a
      >
    </section>
  </div>
</template>
