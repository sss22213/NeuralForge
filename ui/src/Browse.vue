<script setup>
import { tr, sourceStatus } from "./i18n";
import { ref, watch, onMounted, onUnmounted, computed } from "vue";
import {
  SlidersHorizontal,
  LayoutGrid,
  List,
  Search,
  ChevronDown,
  ChevronUp,
  ArrowDownWideNarrow,
  Heart,
  Download,
  Clock3,
  Database,
  Boxes,
  FileBox,
  LockKeyhole,
  Bookmark,
  Check,
  MessageCircle,
  ArrowRight,
  FolderPlus,
  X,
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  UserPlus,
  Layers3,
  ShieldCheck,
} from "lucide-vue-next";
import {
  api,
  run,
  go,
  route,
  params,
  current,
  me,
  login,
  toggleMark,
  age,
  size,
} from "./lib";
import Art from "./Art.vue";
import Emblem from "./Emblem.vue";
const mode = route()[0],
  author = route()[1];
const title =
  mode === "mine" ? "我的模型" : mode === "author" ? "@" + author : "探索模型";
let f = ref(params()),
  list = ref(localStorage.layout === "list"),
  filters = ref(false),
  collapsed = ref({}),
  data = ref({ items: [], options: {}, total: 0 }),
  loading = ref(true),
  input = ref(null),
  collections = ref([]),
  query = ref(f.value.q || "");
let timer,
  timeout,
  loadId = 0;
const sections = [
  ["task", "任務類型"],
  ["format", "模型格式"],
  ["language", "語言"],
  ["license", "授權條款"],
  ["base", "基底模型"],
];
const keyOf = (k) => ({ format: "fmt", language: "lang" })[k] || k;
const options = (k) => [
  ...new Set([
    ...(data.value.options[k] || []),
    ...({ format: ["Safetensors", "GGUF", "LoRA"] }[k] || []),
  ]),
];
const active = computed(() =>
  Object.entries(f.value).filter(([k]) => !["sort", "q", "page"].includes(k)),
);
const sort = ref(f.value.sort || "latest");
const apply = (change = {}) => {
  let next = {
    ...f.value,
    q: query.value.trim(),
    sort: sort.value,
    page: "",
    ...change,
  };
  const search = new URLSearchParams(
    Object.entries(next).filter(
      ([k, v]) => v && !(k == "sort" && v === "latest"),
    ),
  ).toString();
  const url = current.value.split("?")[0] + (search ? "?" + search : "");
  history.replaceState(null, "", "#" + url);
  current.value = url;
};
function key(e) {
  if (
    e.key === "/" &&
    input.value &&
    !["INPUT", "TEXTAREA"].includes(e.target.tagName)
  ) {
    e.preventDefault();
    input.value.focus();
  }
}
function layout(b) {
  list.value = b;
  localStorage.layout = b ? "list" : "grid";
}
function clear() {
  query.value = "";
  sort.value = "latest";
  f.value = {};
  apply();
}
async function load() {
  f.value = params();
  query.value = f.value.q || "";
  sort.value = f.value.sort || "latest";
  const id = ++loadId;
  await run(async () => {
    const res = await api(
      "/models?" +
        new URLSearchParams({
          ...f.value,
          author: mode === "author" ? author : "",
          scope: mode === "mine" ? "mine" : "public",
        }),
    );
    if (id === loadId) data.value = res;
  });
  loading.value = false;
}
watch(current, load);
onMounted(() => {
  load();
  if (mode === "mine")
    timer = setInterval(() => {
      if (!document.hidden && query.value === (params().q || "")) load();
    }, 15000);
  window.addEventListener("keydown", key);
  if (mode === "author")
    run(
      async () =>
        (collections.value = await api("/collections?author=" + author)),
    );
});
onUnmounted(() => {
  clearInterval(timer);
  clearTimeout(timeout);
  window.removeEventListener("keydown", key);
});
function search() {
  clearTimeout(timeout);
  timeout = setTimeout(() => apply(), 250);
}
</script>
<template>
  <section class="hero">
    <Art />
    <div class="hero-copy">
      <h1>{{ tr(title) }}</h1>
      <p v-if="!mode">{{ tr("探索、分享模型，從這裡開始你的下一次訓練。") }}</p>
      <p v-else-if="mode === 'mine'">{{ tr("管理你的模型、檔案與版本。") }}</p>
      <button
        v-else-if="author !== me.name"
        class="follow"
        @click="run(() => toggleMark({ owner: author }, 'follow'))"
      >
        <UserPlus />{{
          me.following.includes(author) ? tr("取消追蹤") : tr("追蹤作者")
        }}
      </button>
      <div class="search">
        <Search /><input
          ref="input"
          type="search"
          :placeholder="tr('搜尋模型、作者或標籤…')"
          v-model="query"
          @input="search"
          @keyup.enter="apply()"
          :aria-label="tr('搜尋模型')"
        /><kbd>/</kbd>
      </div>
    </div>
  </section>
  <section v-if="collections.length" class="panel">
    <details v-for="c in collections" class="lineBlock">
      <summary>{{ c.title }} · {{ c.items.length }} {{ tr("個模型") }}</summary>
      <p v-for="i in c.items">
        <a :href="'#/v/' + i.vid">{{ i.owner }} / {{ i.name }}</a
        >　{{ i.note }}
      </p>
    </details>
  </section>
  <div class="explore">
    <aside :class="{ expanded: filters }">
      <div class="row filterHead">
        <SlidersHorizontal />
        <h3>{{ tr("篩選條件") }}</h3>
        <button
          v-if="active.length || query || sort != 'latest'"
          class="push link"
          @click="clear"
        >
          {{ tr("清除全部") }}</button><button
          v-else
          class="push icon hamburger"
          @click="filters = false"
        >
          <X />
        </button>
      </div>
      <template v-for="[k, label] in sections"
        ><section v-if="options(k).length" class="filters">
          <button class="full" @click="collapsed[k] = !collapsed[k]">
            {{ tr(label)
            }}<ChevronDown v-if="collapsed[k]" class="push" /><ChevronUp
              v-else
              class="push"
            />
          </button>
          <template v-if="!collapsed[k]"
            ><label v-for="v in options(k)" class="choice"
              ><input
                type="checkbox"
                :checked="f[keyOf(k)] === v"
                @change="apply({ [keyOf(k)]: f[keyOf(k)] === v ? '' : v })"
              /><span>{{ v }}</span></label
            ></template
          >
        </section></template
      >
      <section class="filters">
        <label class="choice"
          ><input
            type="checkbox"
            :checked="!!f.chat"
            @change="apply({ chat: f.chat ? '' : 'true' })"
          />{{ tr("可試聊") }}</label
        >
      </section>
    </aside>
    <div class="results">
      <div class="row toolbar">
        <button class="outline hamburger" @click="filters = !filters">
          <SlidersHorizontal />{{ tr("篩選") }}
        </button>
        <h2>
          {{
            active.length || query
              ? tr("搜尋結果")
              : mode
                ? tr("模型列表")
                : tr("所有模型")
          }}
        </h2>
        <span class="number">{{ data.total }}</span>
        <div class="push row controls">
          <div class="sort">
            <ArrowDownWideNarrow /><select
              :aria-label="tr('排序方式')"
              v-model="sort"
              @change="apply()"
            >
              <option value="latest">{{ tr("最近更新") }}</option>
              <option value="popular">{{ tr("近七日熱門") }}</option>
              <option value="downloads">{{ tr("下載最多") }}</option>
              <option value="likes">{{ tr("最多人讚") }}</option></select
            ><ChevronDown />
          </div>
          <div class="seg">
            <button
              :class="{ on: !list }"
              :title="tr('網格')"
              @click="layout(false)"
            >
              <LayoutGrid /></button
            ><button
              :class="{ on: list }"
              :title="tr('列表')"
              @click="layout(true)"
            >
              <List />
            </button>
          </div>
        </div>
      </div>
      <div class="row chips" v-if="active.length">
        <button v-for="[k, v] in active" @click="apply({ [k]: '' })">
          {{ k == "chat" ? tr("可試聊") : v }} <X />
        </button>
      </div>
      <section v-if="!data.total" class="empty panel">
        <Boxes />
        <h2>
          {{
            loading
              ? tr("載入模型中…")
              : query || active.length
                ? tr("找不到符合的模型")
                : tr("還沒有模型")
          }}
        </h2>
        <button v-if="active.length || query" class="outline" @click="clear">
          {{ tr("清除搜尋與篩選") }}</button><button
          v-else-if="!loading"
          class="primary"
          @click="login() && go('/upload')"
        >
          <FolderPlus />{{ tr("上傳第一個模型") }}
        </button>
      </section>
      <section class="cards" :class="{ list }">
        <article v-for="m in data.items" :key="m.id" class="card">
          <div class="row heading">
            <Emblem :name="m.name" />
            <div class="names">
              <a class="modelname" :href="'#/v/' + m.id" :title="m.name">{{
                m.name
              }}</a><a class="author" :href="'#/author/' + m.owner">{{
                m.owner
              }}</a>
            </div>
            <button
              v-if="m.published"
              class="fav push"
              :class="{ liked: m.marks.includes('like') }"
              @click="run(() => toggleMark(m, 'like'))"
              :title="tr('按讚')"
            >
              <Heart />{{ m.likes }}</button
            ><LockKeyhole v-else class="push" />
          </div>
          <p v-if="m.source_label">
            <small>{{ tr(m.source_label) }}</small>
          </p>
          <p v-else>
            {{ m.card.readme.replace(/[#*`]/g, "").trim().split("\n")[0] }}
          </p>
          <div class="row tags">
            <span class="pill task">{{
              m.source_state ? tr(m.card.task) : m.card.task
            }}</span><span class="pill">{{ m.card.format }}</span
            ><span
              class="pill"
              v-if="m.source_state"
              :class="{
                task: m.source_state === 'ready',
                danger: m.source_state === 'blocked',
              }"
              >{{ sourceStatus(m.source_state) }}</span
            ><span class="pill" v-else-if="m.chat">{{ tr("試聊") }}</span
            ><span v-else class="pill">{{ m.card.language }}</span>
          </div>
          <footer class="row">
            <span
              v-if="!m.source_state || m.source_state === 'ready'"
              :title="tr('檔案已檢查 · 行為') + tr(m.behavior)"
              class="scanIcon"
              ><ShieldCheck /></span
            ><span :title="tr('下載請求')"><Download />{{ m.downloads }}</span
            ><span><Database />{{ size(m.bytes) }}</span
            ><span class="push"><Clock3 />{{ age(m.created) }}</span>
          </footer>
        </article>
      </section>
      <div v-if="data.total > 18" class="pager row">
        <button
          class="outline"
          :disabled="!f.page || +f.page === 1"
          @click="apply({ page: +f.page - 1 })"
        >
          <ChevronLeft /></button
        >{{ f.page || 1 }} / {{ Math.ceil(data.total / 18)
        }}<button
          class="outline"
          :disabled="(f.page || 1) * 18 >= data.total"
          @click="apply({ page: +(f.page || 1) + 1 })"
        >
          <ChevronRight />
        </button>
      </div>
    </div>
  </div>
</template>
