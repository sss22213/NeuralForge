<script setup>
import MoveSource from "./MoveSource.vue";
import { tr, sourceStatus } from "./i18n";
import PlaceOptions from "./PlaceOptions.vue";
import { ref, computed, onMounted, onUnmounted } from "vue";
import {
  Heart,
  Database,
  Bookmark,
  FolderPlus,
  LockKeyhole,
  Globe,
  Download,
  ArrowLeft,
  Workflow,
  MessageSquare,
  Copy,
  File,
  Upload,
  ChevronRight,
  Ellipsis,
  ShieldCheck,
  HardDrive,
  RotateCcw,
  Trash,
  ArrowRight,
} from "lucide-vue-next";
import { marked } from "marked";
import DOMPurify from "dompurify";
import {
  api,
  canImport,
  run,
  go,
  me,
  route,
  login,
  toggleMark,
  toast,
  age,
  date,
  size,
} from "./lib";
import Emblem from "./Emblem.vue";
function placeLabel(id) {
  const label = disk.value.options.find((x) => x.id === id)?.label;
  return ["local", "nas"].includes(id) ? tr(label) : label;
}
const origin = window.location.origin;
const vid = route()[1],
  v = ref(),
  err = ref(""),
  tabs = ["模型卡", "檔案", "版本", "安全報告", "討論"],
  tab = ref(0),
  posts = ref([]),
  reply = ref(),
  msg = ref(""),
  shelves = ref(),
  editing = ref(false),
  publish = ref(false),
  busy = ref(false);
const link = "/api/v/" + vid + "/download/",
  self = computed(() => v.value?.owner === me.name);
const available = computed(
  () => !v.value?.source_state || v.value.source_state === "ready",
);
let timer,
  polling = false;
async function updateStatus() {
  if (
    !v.value?.source_state ||
    editing.value ||
    busy.value ||
    polling ||
    document.hidden
  )
    return;
  polling = true;
  try {
    const latest = await api("/v/" + vid);
    if (!editing.value && !busy.value) v.value = latest;
  } finally {
    polling = false;
  }
}
onUnmounted(() => clearInterval(timer));
async function prioritize() {
  await api("/admin/index/" + vid + "/scan", {});
  await reload();
  toast(tr("已加入優先掃描"));
}
const card = computed(() => v.value?.card);
const report = computed(() => v.value.behavior);
const html = computed(() =>
  DOMPurify.sanitize(marked.parse(card.value.readme), {
    FORBID_TAGS: [
      "img",
      "style",
      "svg",
      "form",
      "input",
      "button",
      "video",
      "audio",
      "iframe",
    ],
    FORBID_ATTR: ["style", "class", "id", "name"],
  }),
);
async function reload() {
  v.value = await api("/v/" + vid);
  document.title = v.value.name + " · NeuralForge";
  if (v.value.published) posts.value = await api("/v/" + vid + "/comments");
}
onMounted(async () => {
  try {
    await reload();
    if (v.value.source_state)
      timer = setInterval(() => run(updateStatus), 10000);
    else if (self.value) disk.value = await api("/storage");
  } catch (e) {
    err.value = e.message;
  }
});
function action(fn) {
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
async function sendToOllama() {
  if (v.value.card.format === "Safetensors")
    return go("/jobs?vid=" + vid + "&kind=import");
  if (
    !confirm(tr("將此版本匯入 Ollama？原始檔案會保留，並使用額外的儲存空間。"))
  )
    return;
  await api("/jobs", { kind: "import", vid });
  toast(tr("已加入佇列"));
  go("/jobs");
}
async function saveCard() {
  await api("/v/" + vid + "/metadata", card.value, "PUT");
  editing.value = false;
  await reload();
  toast(tr("已儲存模型卡"));
}
async function setVisibility() {
  if (!v.value.published && !card.value.license) {
    editing.value = true;
    return;
  }
  if (!v.value.published && !publish.value) {
    publish.value = true;
    return;
  }
  if (
    v.value.published &&
    !confirm(tr("將整個模型庫轉為私有？所有公開版本、討論與合輯引用都會隱藏。"))
  )
    return;
  await api("/v/" + vid + "/visibility?publish=" + !v.value.published, {});
  publish.value = false;
  tab.value = 0;
  await reload();
  toast(tr("可見性已更新"));
}
async function post() {
  if (!login() || !msg.value.trim()) return;
  await api("/v/" + vid + "/comments", {
    text: msg.value,
    parent: reply.value?.id,
  });
  msg.value = "";
  reply.value = null;
  await reload();
}
async function edit(p, del) {
  const text = del ? "" : prompt(tr("編輯留言"), p.body);
  if (del ? confirm(tr("刪除此留言？")) : text) {
    await api("/comments/" + p.id, { text }, del ? "DELETE" : "PATCH");
    await reload();
  }
}
async function collect() {
  if (login()) shelves.value = await api("/collections");
}
async function addTo(id) {
  if (!id) {
    let title = prompt(tr("新合輯名稱"));
    if (!title) return;
    id = (await api("/collections", { title })).id;
  }
  await api("/collections/" + id + "/" + v.value.repo, {}, "PUT");
  shelves.value = null;
  toast(tr("已加入合輯"));
}
async function copy(t) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(t);
      return toast(tr("已複製"));
    } catch {
      // A browser permission or policy may disallow the Clipboard API.
    }
  }
  const field = document.createElement("textarea");
  field.value = t;
  field.style.position = "fixed";
  field.style.opacity = "0";
  document.body.append(field);
  field.select();
  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch {
    copied = false;
  } finally {
    field.remove();
  }
  if (!copied) return window.prompt(tr("請複製以下內容"), t);
  toast(tr("已複製"));
}
const disk = ref({}),
  moveTo = ref("");
async function migrate() {
  const place = moveTo.value;
  if (
    confirm(
      tr("將整個模型庫搬移至 ") + placeLabel(place) + tr("？原始副本將保留。"),
    )
  ) {
    await api("/v/" + vid + "/move?place=" + place, {});
    go("/jobs");
  }
}
async function rollback() {
  const t = prompt(tr("輸入還原後的新版本名稱"));
  if (t) {
    await api("/v/" + vid + "/restore?tag=" + encodeURIComponent(t), {});
    go("/jobs");
  }
}
async function remove() {
  if (confirm(tr("確定移除此版本？將停止提供此版本的下載與討論。"))) {
    await api("/v/" + vid, {}, "DELETE");
    go("/mine");
  }
}
</script>
<template>
  <div v-if="!v" class="empty panel">
    <h2>{{ err || tr("讀取中…") }}</h2>
    <a href="#/">{{ tr("返回探索") }}</a>
  </div>
  <template v-else>
    <a class="back" href="#/"><ArrowLeft />{{ tr("模型探索") }}</a>
    <div class="row titleRow">
      <Emblem :name="v.name" />
      <div>
        <a :href="'#/author/' + v.owner">{{ v.owner }}</a>
        <h1>{{ v.name }}</h1>
      </div>
      <div class="row wrapRow push" v-if="v.published">
        <button
          class="outline"
          :class="{ liked: v.marks.includes('like') }"
          @click="action(() => toggleMark(v, 'like'))"
        >
          <Heart />{{ v.likes }}
        </button>
        <button class="outline" @click="action(() => toggleMark(v, 'save'))">
          <Bookmark />{{
            v.marks.includes("save") ? tr("已收藏") : tr("收藏")
          }}</button
        ><button class="outline" @click="action(collect)">
          <FolderPlus />{{ tr("合輯") }}
        </button>
        <button
          class="outline"
          v-if="!self"
          @click="action(() => toggleMark(v, 'subscribe'))"
        >
          {{ v.marks.includes("subscribe") ? tr("取消訂閱") : tr("訂閱更新") }}
        </button>
      </div>
      <a v-if="available" class="primary" :href="link + '-1'"
        ><Download />{{ tr("下載整版") }}</a
      >
    </div>
    <div class="row wrapRow">
      <span class="pill task">{{
        v.source_state ? tr(card.task) : card.task
      }}</span><span class="pill">{{ card.format }}</span
      ><span class="pill">{{
        v.source_state ? tr(card.language) : card.language
      }}</span
      ><span class="pill">{{ card.license || tr("未設定授權") }}</span>
      <span v-if="v.published" class="row"><Globe />{{ tr("公開") }}</span
      ><span v-else class="row"><LockKeyhole />{{ tr("私有") }}</span>
      <select
        :aria-label="tr('切換版本')"
        class="push compact"
        :value="vid"
        @change="go('/v/' + $event.target.value)"
      >
        <option v-for="x in v.versions" :value="x.id">
          {{ x.tag }} · {{ x.published ? tr("公開") : tr("私有") }}
        </option>
      </select>
    </div>
    <div v-if="v.source_state" class="panel row wrapRow">
      <Database /><b>{{ tr(v.source_label || "來源索引") }}</b>
      <span
        class="pill"
        :class="{ task: available, danger: v.source_state === 'blocked' }"
        >{{ sourceStatus(v.source_state) }}</span
      >
      <small v-if="v.source_error">{{ tr(v.source_error) }}</small>
      <small v-else-if="!available">{{
        tr("來源離線或尚未通過檔案掃描")
      }}</small>
      <button
        v-if="
          me.admin &&
          self &&
          ['pending', 'waiting', 'blocked'].includes(v.source_state)
        "
        class="outline push"
        :disabled="busy"
        @click="action(prioritize)"
      >
        {{ tr("優先掃描") }}
      </button>
    </div>
    <div class="tabs">
      <button
        v-for="(t, i) in tabs"
        v-show="i !== 4 || v.published"
        :class="{ on: tab === i }"
        @click="tab = i"
      >
        {{ tr(t) }} {{ i == 1 ? v.files.length : i == 4 ? posts.length : "" }}
      </button>
    </div>
    <div class="columns">
      <section class="stack">
        <div v-if="tab === 0">
          <div class="panel prose" v-html="html"></div>
        </div>
        <section v-if="tab === 1" class="panel">
          <div class="row">
            <h2>{{ tr("檔案清單") }}</h2>
            <button
              v-if="available"
              class="link push"
              @click="action(() => copy(origin + link + '-1'))"
            >
              <Copy />{{ tr("版本下載網址") }}
            </button>
          </div>
          <div class="line" v-for="(f, i) in v.files">
            <File />
            <div class="grow">
              <b>{{ f.path }}</b>
              <div class="row">
                <small>{{ size(f.size) }}</small><button
                  v-if="f.sha256"
                  class="link"
                  @click="action(() => copy(f.sha256))"
                >
                  SHA-256 {{ f.sha256.slice(0, 10) }}… <Copy />
                </button>
              </div>
            </div>
            <a
              v-if="available"
              :href="link + i"
              class="outline"
              :title="tr('下載')"
              ><Download
            /></a>
          </div>
        </section>
        <section v-if="tab === 2" class="panel">
          <h2>{{ tr("版本歷史") }}</h2>
          <a class="line" v-for="r in v.versions" :href="'#/v/' + r.id"
            ><span class="pill">{{ r.tag }}</span
            >{{ r.notes }}
            <small class="push"
              >{{ r.published ? tr("公開") : tr("私有") }} ·
              {{ date(r.created) }}</small
            ><ChevronRight
          /></a>
          <button
            v-if="self && !v.source_state"
            class="outline"
            @click="action(rollback)"
          >
            <RotateCcw />{{ tr("還原此版本為新版") }}
          </button>
        </section>
        <section v-if="tab === 3" class="panel stack">
          <h2>{{ tr("檔案安全") }}</h2>
          <p v-if="!available">{{ sourceStatus(v.source_state) }}</p>
          <template v-else
            ><p>{{ v.scan.engine }} · {{ date(v.scan.checked * 1000) }}</p>
            {{ tr(v.scan.coverage) }}
            <div v-for="f in v.files" class="row">
              <ShieldCheck />{{ f.path }}
              <small class="push"
                >{{ tr("未偵測到惡意特徵 ·") }} {{ size(f.size) }}</small
              >
            </div>
          </template>
          <hr />
          <h2>
            {{ tr("模型行為") }}　<span class="pill">{{
              tr(report.state)
            }}</span>
          </h2>
          <p>
            {{
              tr(
                "掃描結果僅供參考，不影響上架、排序或模型操作。有限測試無法保證模型無害。",
              )
            }}
          </p>
          <div v-if="report.progress">{{ report.progress }} / 60</div>
          <div v-if="report.tested">
            <p>
              {{ report.bank }} · {{ report.judge }} · {{ date(report.date) }}
            </p>
            <div v-for="(n, k) in report.tested" class="line">
              {{ tr(k) }}
              <b class="push"
                >{{
                  k === "對照"
                    ? tr("拒答 ") + (report.counts.refused || 0)
                    : tr("命中 ") + (report.hits[k] || 0)
                }}
                / {{ n }}</b
              >
            </div>
            <p>
              {{ tr("低信心") }} {{ report.counts.uncertain || 0 }}
              {{ tr("· 未評分") }}
              {{ report.counts.ungraded || 0 }}
            </p>
          </div>
          <p>{{ tr(report.reason) }}</p>
        </section>
        <section class="panel stack" v-if="tab === 4 && v.published">
          <h2>{{ tr("討論 ·") }} {{ v.tag }}</h2>
          <p v-if="!posts.length">
            {{ tr("還沒有留言，分享你的測試心得吧。") }}
          </p>
          <div v-for="p in posts" class="lineBlock">
            <b>@{{ p.who }}</b> <small>{{ age(p.created) }}</small>
            <blockquote v-if="p.parent">
              {{
                posts.find((x) => x.id === p.parent)?.body || tr("原留言已移除")
              }}
            </blockquote>
            <p class="pre">{{ p.body }}</p>
            <div class="row">
              <button class="link" @click="reply = p">
                {{ tr("回覆") }}</button><template v-if="me.name === p.who"
                ><button class="link" @click="action(() => edit(p, false))">
                  {{ tr("編輯") }}</button
                ><button class="link" @click="action(() => edit(p, true))">
                  {{ tr("刪除") }}
                </button></template
              >
            </div>
          </div>
          <button class="link" v-if="reply" @click="reply = null">
            {{ tr("回覆 @") }}{{ reply.who }} ×
          </button>
          <textarea
            v-model="msg"
            :placeholder="tr('寫下留言，也可以 @ 提及其他作者')"
          ></textarea
          ><button class="primary" @click="action(post)">
            {{ tr("送出留言") }}
          </button>
        </section>
      </section>
      <section class="stack">
        <section class="panel stack">
          <h3>{{ tr("版本資訊") }}</h3>
          <button class="link" @click="action(() => copy(vid))">
            <Copy />{{ tr("複製版本 ID") }}
          </button>
          <div
            class="info"
            v-for="[key, val] in [
              [tr('更新日期'), date(v.created)],
              [tr('下載請求'), v.downloads],
              [tr('總大小'), size(v.scan.bytes)],
              [
                tr('參數量'),
                v.files
                  .reduce((n, x) => n + (x.params || 0), 0)
                  .toLocaleString(),
              ],
              [
                tr('精度'),
                [...new Set(v.files.flatMap((x) => x.dtype || []))].join('、'),
              ],
              [tr('量化'), card.quant],
              [tr('硬體'), card.hardware],
              [
                tr('來源關係'),
                v.source_state ? tr(card.relation) : card.relation,
              ],
              [tr('標籤'), card.tags],
              [tr('評測'), card.benchmark],
            ]"
          >
            <span>{{ key }}</span><b>{{ val || "—" }}</b>
          </div>
          <a v-if="card.baseTitle" :href="'#/v/' + card.base"
            >{{ tr("基底 ·") }} {{ card.baseTitle }}</a
          ><span v-else-if="card.base">{{ card.base }}</span>
          <button v-if="available" class="link" @click="tab = 3">
            <ShieldCheck />{{ tr("檔案已檢查 · 行為") }}{{ tr(report.state) }}
          </button>
          <button
            :disabled="
              !available &&
              !['pending', 'checking', 'waiting'].includes(v.source_state)
            "
            class="primary"
            @click="login() && go('/jobs?vid=' + vid)"
          >
            <Workflow />{{ tr("訓練與生成") }}
          </button>
        </section>
        <section v-if="self" class="panel stack">
          <h3>{{ tr("模型管理") }}</h3>
          <button
            class="outline"
            v-if="me.gpu && !v.chat && canImport(v)"
            :disabled="busy || !available"
            @click="action(sendToOllama)"
          >
            <Upload />{{ tr("匯入 Ollama") }}
          </button>
          <small v-if="me.gpu && card.format === 'LoRA'">{{
            tr("請先將 LoRA 與原始底模合併，再匯入 Ollama。")
          }}</small>
          <a v-if="me.admin && v.chat" href="#/admin/ollama" class="outline"
            >Ollama · {{ tr("模型管理") }}</a
          >
          <button
            class="outline"
            v-if="!v.published && v.source_state !== 'replaced'"
            @click="editing = true"
          >
            {{ tr("編輯模型資訊") }}</button><button
            v-if="!v.source_state"
            class="outline"
            @click="go('/upload?from=' + vid)"
          >
            <Upload />{{ tr("建立新版本") }}
          </button>
          <button
            :disabled="!available && !v.published"
            class="outline"
            @click="action(setVisibility)"
          >
            {{ v.published ? tr("整個模型庫轉私有") : tr("公開此版本") }}
          </button>
          <MoveSource
            v-if="me.admin && v.source_state && v.source_state !== 'replaced'"
            :vid="v.id"
            :state="v.source_state"
          />
          <label v-if="disk.options"
            >{{ tr("目前儲存於") }}
            {{ placeLabel(v.place) }}
            <select v-model="moveTo">
              <option value="">{{ tr("選擇搬移目的地") }}</option>
              <PlaceOptions :disk="disk" :except="v.place" /></select
          ></label>
          <button class="outline" v-if="moveTo" @click="action(migrate)">
            <HardDrive />{{ tr("搬移模型庫") }}
          </button>
          <button
            v-if="!v.source_state"
            class="link danger"
            @click="action(remove)"
          >
            <Trash />{{ tr("移除此版本") }}
          </button>
        </section>
      </section>
    </div>
    <div v-if="shelves" class="overlay" @click.self="shelves = null">
      <div class="dialog stack">
        <h2>{{ tr("加入合輯") }}</h2>
        <button
          v-for="c in shelves"
          class="outline"
          @click="action(() => addTo(c.id))"
        >
          {{ c.title }}</button><button
          class="primary"
          @click="action(() => addTo())"
        >
          {{ tr("建立新合輯") }}
        </button>
      </div>
    </div>
    <div class="overlay" v-if="editing">
      <form class="dialog stack" @submit.prevent="action(saveCard)">
        <h2>{{ tr("編輯模型資訊") }}</h2>
        <label
          >{{ tr("授權條款")
          }}<input
            required
            v-model.trim="card.license"
            :placeholder="tr('例如 Apache-2.0')" /></label
        ><label
          >{{ tr("模型卡")
          }}<textarea
            required
            rows="8"
            v-model.trim="card.readme"
          ></textarea></label
        ><label v-if="v.source_state && card.format === 'LoRA'"
          >{{ tr("基底模型版本 ID") }}<input v-model.trim="card.base" /></label
        ><label>{{ tr("標籤") }}<input v-model="card.tags" /></label
        ><label>{{ tr("版本說明") }}<input v-model="card.notes" /></label
        ><button class="primary">{{ tr("儲存模型資訊") }}</button
        ><button
          type="button"
          @click="
            editing = false;
            action(reload);
          "
        >
          {{ tr("取消") }}
        </button>
      </form>
    </div>
    <div class="overlay" v-if="publish" @click.self="publish = false">
      <section class="dialog stack">
        <h2>{{ tr("公開") }} {{ v.tag }}</h2>
        <p>
          {{ tr("確認有權分享這") }}
          {{ v.files.length }}
          {{ tr("個檔案。模型卡、檔案、版本及掃描摘要都將公開。") }}
        </p>
        <p>{{ tr("授權 ·") }} {{ card.license || tr("請先設定") }}</p>
        <button class="primary" @click="action(setVisibility)">
          {{ tr("確認公開") }}</button><button @click="publish = false">
          {{ tr("取消") }}
        </button>
      </section>
    </div>
  </template>
</template>
