<script setup>
import { tr } from "./i18n";
import Utilities from "./Utilities.vue";
import { watchEffect, ref, computed, onMounted, onUnmounted } from "vue";
import {
  Compass,
  Settings2,
  Layers3,
  Database,
  Boxes,
  Workflow,
  Bell,
  Upload,
  User,
  LogOut,
  X,
  ChevronDown,
  Bookmark,
  Check,
  LibraryBig,
  Menu,
  Server,
  ArrowLeft,
} from "lucide-vue-next";
import {
  api,
  run,
  go,
  identity,
  login,
  route,
  current,
  me,
  status,
  modal,
  toast,
  refresh,
  size,
  age,
} from "./lib";
import Browse from "./Browse.vue";
import Detail from "./Detail.vue";
import UploadPage from "./UploadPage.vue";
import Workspace from "./Workspace.vue";
import AdminPage from "./AdminPage.vue";
import Shelves from "./Shelves.vue";
const nav = [
  ["", "探索模型", Compass],
  ["mine", "我的模型", Boxes],
  ["jobs", "任務中心", Workflow],
  ["data", "訓練資料", Database],
  ["shelves", "收藏合輯", LibraryBig],
];
const page = computed(() => route()[0]),
  name = ref(""),
  password = ref(""),
  invite = ref(""),
  busy = ref(false),
  menu = ref(false),
  mobile = ref(false),
  notes = ref([]),
  ready = ref(false),
  disk = ref();
const showPage = computed(
  () =>
    ({
      "": Browse,
      mine: Browse,
      author: Browse,
      v: Detail,
      upload: UploadPage,
      jobs: Workspace,
      data: Workspace,
      shelves: Shelves,
      admin: AdminPage,
    })[page.value] || Browse,
);
const header = computed(() =>
  modal.value === "login"
    ? tr("登入 NeuralForge")
    : modal.value === "register"
      ? tr("建立帳號")
      : modal.value === "notes"
        ? tr("站內通知")
        : tr("儲存空間"),
);
watchEffect(() => {
  if (page.value === "v") return;
  const label =
    nav.find(([k]) => k === page.value)?.[1] ||
    { admin: "管理員設定", upload: "上傳模型", author: "作者頁" }[page.value];
  document.title = label ? tr(label) + " · NeuralForge" : "NeuralForge";
});
function navigate(p) {
  menu.value = mobile.value = false;
  if (p && !login()) return;
  go("/" + p);
}
function moved() {
  current.value = location.hash.slice(1) || "/";
  menu.value = mobile.value = false;
  modal.value = "";
  window.scrollTo(0, 0);
}
function key(e) {
  if (e.key === "Escape") {
    menu.value = false;
    modal.value = "";
  }
}
let timer;
onMounted(async () => {
  window.addEventListener("hashchange", moved);
  window.addEventListener("keydown", key);
  await run(identity);
  ready.value = true;
  timer = setInterval(() => run(identity), 30000);
});
onUnmounted(() => clearInterval(timer));
async function authenticate() {
  busy.value = true;
  await run(async () => {
    await api("/auth/" + modal.value, {
      name: name.value,
      password: password.value,
      invite: invite.value,
    });
    password.value = "";
    modal.value = "";
    await identity();
    refresh.value++;
    toast(tr("已登入 ") + me.name);
  });
  busy.value = false;
}
function logout() {
  run(async () => {
    await api("/logout", {});
    location.href = "/";
    location.reload();
  });
}
function showNotes() {
  run(async () => {
    notes.value = await api("/notifications");
    modal.value = "notes";
    await api("/notifications/read", {});
    me.unread = 0;
  });
}
function showStorage() {
  run(async () => {
    disk.value = await api("/storage");
    modal.value = "disk";
  });
}
</script>
<template>
  <header class="topbar" @click.self="menu = false">
    <div class="wrap bar">
      <button
        class="logo"
        @click="go('/')"
        :aria-label="tr('NeuralForge 首頁')"
      >
        <img src="./neuralforge.svg" width="33" height="33" alt="" />
        <span>Neural<strong>Forge</strong></span>
      </button>
      <nav :class="{ open: mobile }">
        <button
          v-for="[p, title, I] in nav"
          :class="{ selected: p === page }"
          @click="navigate(p)"
        >
          <component :is="I" />{{ tr(title) }}
        </button>
        <button
          v-if="me.admin"
          :class="{ selected: page === 'admin' }"
          @click="navigate('admin')"
        >
          <Settings2 />{{ tr("管理設定") }}
        </button>
      </nav>
      <div class="push row">
        <template v-if="me.name">
          <button class="icon" @click="showNotes" :title="tr('通知')">
            <Bell /><i v-if="me.unread" class="dot" />
          </button>
          <button class="avatar" @click="menu = !menu">
            {{ me.name[0].toUpperCase() }}
          </button>
          <div class="popover" v-if="menu" @click="menu = false">
            <b>@{{ me.name }}</b
            ><button @click="go('/author/' + me.name)">
              <User />{{ tr("作者頁") }}</button
            ><button v-if="me.admin" @click="go('/admin')">
              <Settings2 />{{ tr("管理員設定") }}</button
            ><button @click="showStorage"><Server />{{ tr("儲存空間") }}</button
            ><button @click="logout"><LogOut />{{ tr("登出") }}</button>
          </div>
        </template>
        <button v-else class="login" @click="modal = 'login'">
          <User />{{ tr("登入") }}
        </button>
        <button
          class="primary"
          :aria-label="tr('上傳模型')"
          :title="tr('上傳模型')"
          @click="navigate('upload')"
        >
          <Upload /><span>{{ tr("上傳模型") }}</span>
        </button>
        <button class="icon hamburger" @click="mobile = !mobile">
          <Menu />
        </button>
      </div>
    </div>
  </header>
  <Utilities />
  <main
    v-if="ready"
    class="wrap content"
    @click="
      menu = false;
      mobile = false;
    "
  >
    <section
      class="panel empty"
      v-if="
        !me.name &&
        ['upload', 'mine', 'shelves', 'jobs', 'data', 'admin'].includes(page)
      "
    >
      <User />
      <h2>{{ tr("請先登入") }}</h2>
      <button class="primary" @click="login">
        {{ tr("登入 NeuralForge") }}
      </button>
    </section>
    <section class="panel empty" v-else-if="page === 'admin' && !me.admin">
      <h2>{{ tr("僅限管理員使用") }}</h2>
      <a href="#/">{{ tr("返回模型探索") }}</a>
    </section>
    <component v-else :is="showPage" :key="current.split('?')[0] + refresh" />
  </main>
  <div
    v-if="modal && modal !== 'services'"
    class="overlay"
    @mousedown.self="modal = ''"
  >
    <section class="dialog">
      <div class="row">
        <h2>{{ header }}</h2>
        <button class="icon push" @click="modal = ''"><X /></button>
      </div>
      <form
        v-if="['login', 'register'].includes(modal)"
        @submit.prevent="authenticate"
        class="stack"
      >
        <label
          >{{ tr("帳號")
          }}<input
            required
            pattern="[a-z0-9][a-z0-9_-]{1,31}"
            v-model.trim="name"
            autofocus
            :placeholder="tr('小寫英文、數字、底線或連字號')"
            autocomplete="username"
        /></label>
        <label
          >{{ tr("密碼")
          }}<input
            required
            type="password"
            minlength="8"
            v-model="password"
            :placeholder="tr('至少 8 個字元')"
            :autocomplete="
              modal == 'login' ? 'current-password' : 'new-password'
            "
        /></label>
        <label v-if="me.invite && modal == 'register'"
          >{{ tr("邀請碼") }}<input required v-model="invite"
        /></label>
        <button class="primary" :disabled="busy">
          {{ modal == "login" ? tr("登入") : tr("建立帳號") }}
        </button>
        <button
          type="button"
          class="link"
          @click="modal = modal == 'login' ? 'register' : 'login'"
        >
          {{
            modal == "login" ? tr("還沒有帳號？立即註冊") : tr("已有帳號？登入")
          }}
        </button>
      </form>
      <template v-else-if="modal == 'notes'"
        ><p v-if="!notes.length">{{ tr("目前沒有新通知。") }}</p>
        <button v-for="n in notes" class="line full" @click="go('/v/' + n.vid)">
          {{ n.name }} · {{ n.tag }}　{{ tr(n.body)
          }}<small class="push">{{ age(n.created) }}</small>
        </button></template
      >
      <template v-else-if="disk">
        <div v-for="p in disk.options" class="line">
          <b>{{
            ["local", "nas"].includes(p.id) ? tr(p.label) : p.label
          }}</b><small v-if="p.id === disk.default" class="pill task">{{
            tr("預設")
          }}</small>
          <span class="push">{{
            p.online
              ? tr("可用 ") + size(p.free) + " / " + size(p.total)
              : p.id === "nas" && !disk.configured
                ? tr("未設定")
                : tr("離線或識別不符")
          }}</span>
        </div>
      </template>
    </section>
  </div>
  <div class="toast" role="status" v-if="status">{{ status }}</div>
</template>
