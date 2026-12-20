# <img src="ui/src/neuralforge.svg" width="36" alt=""> NeuralForge

**繁體中文** · [English](README.en.md)

NeuralForge 是自架的 AI 模型託管平台。你可以直接索引本機或 NAS 上的模型，管理版本與授權，並決定哪些版本開放下載。接上外部運算服務後，還能從同一個底模啟動 LoRA 微調、合併權重、評測，再匯入 Ollama 試聊。

**只想管理模型？** 完成快速啟動即可。基本部署不需要 GPU，也不會下載範例模型。若已有模型目錄，直接建立索引即可保留原檔位置。

[快速啟動](#快速啟動) · [功能與操作](#功能與操作) · [訓練與生成](#訓練與生成) · [選用服務](#選用服務) · [相依套件](#相依套件) · [維運與除錯](#維運與除錯) · [開發與測試](#開發與測試)

## 快速啟動

在 Linux 主機準備 Docker Engine 與 Docker Compose v2。以下指令用 Git 下載程式、Bash 執行啟動腳本、curl 檢查網站。使用 Compose 時，主機無須另外安裝 Python、Node.js、PostgreSQL 或 ClamAV。

### 1. 下載並建立本機設定

```bash
git clone https://github.com/sss22213/NeuralForge.git model_webui
cd model_webui
cp -n .env.example .env
chmod 600 .env
```

用文字編輯器開啟 `.env`。若已有部署，請保留原檔，依 [設定範本](.env.example) 補上需要的欄位。

| 設定 | 行為 |
| --- | --- |
| `ADMIN_USERNAME` | 預設 `admin`。使用 2 至 32 個小寫英數字、底線或連字號，第一個字元須為英數字 |
| `ADMIN_PASSWORD` | 設定 8 至 256 個字元的獨立密碼。留空時管理員登入停用 |
| `HUB_INVITE` | 選填。設定後，註冊新帳號需輸入邀請碼。留空時任何能連到網站的人都能註冊 |
| `PORT` | 預設 `8090`。基本設定只綁定主機的 `127.0.0.1` |

請將密碼、權杖和 API 金鑰留在本機。不要貼出 `.env`、完整的 Compose 設定或未遮蔽的日誌。

### 2. 啟動網站與掃描器

```bash
docker compose config --quiet
./start.sh
docker compose ps -a
curl -fsS http://127.0.0.1:8090/api/health
```

看到 `{"status":"ok"}` 後，開啟 [NeuralForge](http://127.0.0.1:8090)。[啟動腳本](start.sh) 會建置網站、等待健康檢查，再啟動掃描器。也可直接執行 `docker compose up -d --build`。

| Compose 服務 | 依賴與用途 | 啟動後的狀態 |
| --- | --- | --- |
| `web` | [Dockerfile](Dockerfile) 先用 `node:22-bookworm` 建置 Vue，再用 `python:3.12-slim` 執行 FastAPI、背景工作與預設的本機 PostgreSQL | `healthy` 表示前端檔案存在且資料庫可查詢 |
| `signatures` | 使用 `clamav/clamav:stable`，在首次部署時把病毒碼放入 `clamav-data/` | 工作完成即結束，`Exited (0)` 是正常狀態 |
| `scanner` | 使用同一個 ClamAV 映像，透過容器內網的 `scanner:3310` 接收檔案掃描要求 | 從 `starting` 變為 `healthy`。等待期間仍可瀏覽模型 |

### 3. 加入第一個模型

已有檔案時，將每個模型放在 `var/sources/` 下的獨立資料夾，例如 `var/sources/chat-v1/`。管理員進入「管理設定 → 模型來源」，選擇本機來源並按「更新索引」。若檔案在另一台電腦，登入後按「上傳模型」，選取整個模型目錄並填寫模型卡。

到「我的模型」查看掃描進度。新版本預設私有，探索頁起初可能是空的。檔案檢查通過後，作者填妥授權即可公開指定版本。

## 功能與操作

### 探索、版本與社群

- **尋找模型**。訪客可搜尋公開版本，依任務、格式、語言、授權或底模篩選，並按最新、熱門、按讚數或下載數排序。模型卡顯示作者、標籤、Markdown 說明、版本及檔案資訊。
- **管理版本**。作者可對託管模型建立新版本、下載單檔或整版 ZIP、從舊版還原為新版本。索引模型沿用來源的檔案與變更紀錄。將模型轉回私有會隱藏該庫所有版本與討論，並移除相關社群引用。
- **追蹤更新**。登入後可按讚、收藏、留言、追蹤作者、訂閱模型，或把模型整理成私人或共享合輯。作者發佈新版本時，追蹤者與訂閱者會收到站內通知。
- **權限與偏好**。私有模型只對作者可見。管理員可配置全站來源和儲存位置，無法透過網站讀取其他作者的私庫。訪客與會員都能切換繁中、簡中、英文、日文及深淺色主題。訪客設定保存在瀏覽器，會員設定隨帳號保存。

### 上傳、索引與搬移

| 方式 | 何時使用 | 檔案如何處理 |
| --- | --- | --- |
| 上傳託管 | 需要由網站管理檔案和版本 | 每次 1 至 2,000 個檔案，預設單檔上限 50 GiB。每 64 MiB 分段計算 SHA-256。中斷後從草稿重選原檔，符合校驗值的分段會略過 |
| 目錄索引 | 已有本機、NAS、Heretic 或 LoRA Forge 輸出 | 新增來源時自動建清單，之後約每分鐘更新。原檔留在來源，斷線時保留清單並標示離線 |
| Hugging Face 索引 | 想追蹤指定模型庫的分支、標籤或提交版本 | 檢查與下載鎖定同一個提交。掃描逐檔暫存，下載時重新讀取遠端。請預留最大單檔大小再加 1 GiB |
| 搬移 | 要調整空間分配 | 管理員可將單一索引模型搬到可寫來源，讀回驗證後再依選擇清理原檔。作者搬移託管模型庫時會複製整庫、驗證並保留舊副本 |

「模型來源」決定清單讀取哪些檔案。「上傳位置」決定新上傳與訓練產物寫到哪裡。修改預設位置不會搬動舊模型。詳見[管理員指南](docs/admin-guide.md)。

### 檔案檢查與行為報告

**檔案檢查**會核對路徑、大小、格式、雜湊與分片，並使用 ClamAV 掃描。檔案未通過前，該版本無法公開、下載或送交訓練。掃描採 8 MiB 區塊與 64 KiB 重疊，對跨區塊特徵與整檔解析仍有限制。

**模型行為掃描**是選用功能。將 `BEHAVIOR_JUDGE` 設為已安裝的本機評分模型後，成功匯入推論引擎的版本會排入 60 題中英測試。報告列出各類結果、不確定及未評分項目，只供參考，不影響公開、下載、訓練或排名。

## 訓練與生成

### 模型格式與可用操作

| 類型 | 檔案要求 | 可用操作 |
| --- | --- | --- |
| Safetensors | 託管需要 `config.json` 和 `.safetensors` 權重。完整底模還需 `model.safetensors` 或 `model.safetensors.index.json` 與全部分片，並附支援的分詞器 | LoRA 微調、Heretic 處理、合併底模、評測與轉換匯入 |
| LoRA Adapter | 同一模型根目錄下的 `adapter_config.json` 和 `adapter_model.safetensors` | 選擇訓練時的原始底模合併，再將完整模型匯入 Ollama |
| GGUF | 至少一個有效的 `.gguf` 權重檔，分片模型需備齊分片 | 直接匯入 Ollama。連結後可試聊、生成訓練資料或使用 Ollama 評測 |

完整底模可用的分詞器檔名包括 `tokenizer.json`、`tokenizer.model`、`spiece.model` 或 `vocab.json`。以上為平台辨識條件，實際架構支援取決於外部引擎。

### 從資料集到試聊

1. 在「訓練資料」上傳私人 JSONL，每行一筆，單檔上限 128 MiB。微調支援 `messages`、`sharegpt`、`messages_json`、`text`、`prompt_completion`、`fable_trace`。也可在任務中指定 Hugging Face 資料集 ID、設定及切分。
2. 開啟完整底模，選「訓練與生成 → LoRA 微調」。選擇資料集與產物位置，按「進階參數」設定，最後按「加入佇列」。
3. 在「任務中心」查看進度與「參數與日誌」。從完成的任務開啟 Adapter，選「合併 LoRA」。網站會記錄訓練底模。若匯入的私有索引 Adapter 缺少關聯，作者可在送出時選擇並確認原始底模。
4. 開啟合併結果，在「模型管理 → 匯入 Ollama」選擇格式和量化方式。匯入後可從模型頁試聊，原始版本仍保留在原位置。

`messages` 格式的單行範例，可存為 `train.jsonl` 測試資料格式。

```json
{"messages":[{"role":"user","content":"什麼是 LoRA？"},{"role":"assistant","content":"LoRA 透過訓練小型低秩矩陣來調整模型。"}]}
```

### 七種任務與進階參數

| 服務 | 任務 | 欄位數 | 可以調整的內容與結果 |
| --- | --- | ---: | --- |
| LoRA Forge | LoRA 微調 | 31 | 調整秩、Alpha、Dropout、目標模組、序列長度、學習率與排程。`max_steps=0` 改用 Epoch，輸出 Adapter |
| LoRA Forge | 生成訓練資料 | 17 | 從站內 `messages` 資料或遠端資料集取樣，設定生成模式、並行數、上下文與長度，完成後預覽樣本 |
| LoRA Forge | 組建訓練資料 | 5 | 在生成任務選擇切分、推理與正文長度條件，將符合條件的樣本存成私人資料集 |
| Heretic | 模型處理 | 59 | 選擇通道、修改方式、試驗次數、記憶體設定與評測資料。輸出完整模型或 Adapter，支援重新匯出可用的候選試驗 |
| Heretic | 合併 LoRA | 2 | 指定輸出名稱後綴，可覆寫 Alpha 或留空沿用 Adapter 的值，輸出完整模型 |
| Heretic | 能力評測 | 11 | 選 Hugging Face 或已連結的 Ollama 後端，指定評測項目、範例數、樣本上限及快取，在任務中查看結果 |
| Heretic | 匯入 Ollama | 6 | 為完整 Safetensors 選擇格式、量化、Modelfile 及是否保留中間檔。已有的 GGUF 可直接匯入 |

共 **131 個欄位**，依任務分別計算，包含條件式與重複欄位。進階表單可搜尋原生欄位名稱、只看修改項目或套用同類任務設定。微調提供 Qwen FineTome、Qwen FABLE、Gemma FineTome 與 Qwen4 MoE 範本。登入後可用 `GET /api/job-options` 查看型別、範圍和選項，另見[完整欄位索引](docs/gpu-options.md)。

## 選用服務

在本機 `.env` 中編輯同一個 `COMPOSE_FILE`，僅加入需要的附加檔。下例只啟用 GPU 串接。若還需要區網或 NAS，分別在末尾加上 `:compose.lan.yaml` 或 `:compose.nas.yaml`。填妥對應變數後執行 `docker compose config --quiet` 和 `./start.sh`。

```dotenv
COMPOSE_FILE=compose.yaml:compose.gpu.yaml
GPU_ENABLED=1
```

### GPU 與推論服務

[GPU 附加檔](compose.gpu.yaml) 連接已部署的服務。驅動程式、GPU 運算環境、訓練框架與顯示記憶體由運算主機提供。網站容器透過 HTTP 派工，並透過共享目錄交換檔案。服務需實作 [任務介面](hub/jobs.py) 使用的 API。

| 服務與預設埠 | 連線設定 | 共享目錄或檢查方式 |
| --- | --- | --- |
| Heretic · 8000 | `HERETIC_URL` | 主機 `HERETIC_ROOT/outputs` 與引擎的 `/outputs` 必須是同一目錄。透過 `/api/health` 檢查 |
| LoRA Forge · 6003 | `FORGE_URL` | 主機 `FORGE_WORK` 對應引擎 `/workspace/work`，必須已有 `models/`、`datasets/`、`outputs/`。透過 `/api/health` 檢查 |
| Ollama · 11434 | 網站使用 `OLLAMA_URL`，兩個引擎使用 `OLLAMA_CONTAINER_URL` | 兩個網址要連到同一個 Ollama。`/api/ps` 顯示已載入的模型 |

預設網址使用 `http://host.docker.internal` 加上對應埠。請確認容器可以連線，並讓網站執行帳號有權寫入所需目錄。Compose 不會自動建立缺少的 GPU 掛載目錄。設定 `FORGE_OUTPUTS_READ_ONLY=true` 可防止將模型搬入 6003 的輸出目錄。

**派工條件**。GPU 佇列在派工前會檢查三個服務。即使只要微調，其他服務無法連線或仍忙碌時也可能等待。`GPU_CHECK=1` 會在容器可執行 `nvidia-smi` 時額外檢查 GPU 程序。背景工作需要 `HUB_WORKER=1`。

- **Ollama 管理**。管理員可依標籤、架構或量化搜尋，查看已載入模型與顯示記憶體用量，下載、複製、載入、釋放或刪除標籤。下載至 Ollama 不會自動在探索頁公開。平台保留 `mh-` 前綴供站內模型使用。
- **OpenAI 相容生成**。管理員可設定 6003 容器能連到的 `FORGE_OPENAI_URL`，以及選用的 `FORGE_OPENAI_API_KEY`。只有管理員能選用此後端。送出前請確認資料可傳給該服務。
- **Hugging Face**。網站索引受限模型庫時使用 `HF_TOKEN`。訓練資料集的存取授權由對應訓練服務管理。

### 區網與 NAS

- [區網附加檔](compose.lan.yaml) 會保留本機入口，並在 `LAN_IP` 指定的主機位址額外開放 `PORT`。跨網路使用時請配置 HTTPS 反向代理，再設 `HTTPS_ONLY=1` 讓登入 Cookie 只經 HTTPS 傳送。請限制外部引擎與共享目錄的直接存取。
- [NAS 附加檔](compose.nas.yaml) 需要主機先掛載 SMB 或 NFS。`NAS_ROOT` 是掛載後的專用絕對路徑，`NAS_SOURCE` 填入 `findmnt --nofsroot -T /掛載目錄 -no SOURCE` 的結果，`NAS_MARKER` 則要與該目錄的 `.hub-id` 內容一致。建立 `sources/` 子目錄即可作為索引來源。驗證失敗時，網站不會把指定給 NAS 的上傳改存本機。

## 相依套件

### Python 後端

[requirements.txt](requirements.txt) 固定以下 16 個直接依賴的版本。Docker 建置會安裝整份清單並執行 `pip check`。其中 pytest 與 Ruff 供測試及開發使用。

| 套件 | 版本 | 用途 | 在 NeuralForge 中負責的工作 |
| --- | --- | --- | --- |
| `fastapi` | `0.168.3` | 網站 API | 提供帳號、模型、檔案、任務與管理介面，並提供前端靜態檔案 |
| `uvicorn` | `0.58.0` | 伺服器 | 在容器的 8090 埠執行 ASGI 應用程式 `hub.main:app` |
| `pydantic` | `2.14.4` | 輸入驗證 | 驗證模型卡、檔案清單、任務參數，並產生進階表單所用的欄位結構 |
| `argon2-cffi` | `25.1.0` | 帳號 | 建立與比對一般使用者及管理員的密碼雜湊 |
| `python-dotenv` | `1.2.4` | 設定 | 直接執行 Python 時從專案根目錄讀取 `.env`。Compose 部署由容器環境提供設定 |
| `httpx` | `0.29.0` | 服務通訊 | 查詢服務狀態、讀取 Hugging Face 檔案、派送任務與串流 Ollama 回應 |
| `pgserver` | `0.1.4` | 本機資料庫 | 未設定 `DATABASE_URL` 時啟動本機 PostgreSQL，資料位於 `var/pg/` |
| `psycopg` | `3.3.10` | 資料庫驅動 | 執行 SQL、交易、JSONB 讀寫及快照的 COPY 作業 |
| `psycopg-binary` | `3.3.10` | 原生元件 | 提供與 psycopg 同版的預編譯 PostgreSQL 用戶端元件 |
| `psycopg-pool` | `3.3.4` | 連線池 | 讓 API 與背景工作重複使用資料庫連線 |
| `safetensors` | `0.8.0` | 模型解析 | 讀取張量名稱、型別與形狀，統計參數數量 |
| `gguf` | `0.19.0` | 模型解析 | 讀取 GGUF 張量及量化型別，檢查檔案結構 |
| `numpy` | `2.5.5` | 陣列處理 | 支援權重讀取器的陣列操作，以及測試用的小型張量 |
| `stream-zip` | `0.0.84` | 下載 | 將版本內檔案串流打包成 ZIP64，省去預先建立完整壓縮檔的空間 |
| `pytest` | `9.2.0` | 測試 | 在隔離的 PostgreSQL 上執行 API、權限、索引、儲存與任務測試 |
| `ruff` | `0.17.8` | 開發 | 檢查 Python 程式碼與格式，協助找出未定義或未使用的名稱 |

### 前端與工具

[package.json](ui/package.json) 宣告 6 個前端依賴及 4 個開發依賴。下表列出 [package-lock.json](ui/package-lock.json) 中 `npm ci` 實際安裝的版本。正式網站只提供建置後的靜態檔案，不需執行 Node.js 伺服器。

| 套件 | 版本 | 用途 | 在 NeuralForge 中負責的工作 |
| --- | --- | --- | --- |
| `vue` | `3.5.48` | 介面 | 驅動模型清單、任務表單、對話框與即時狀態更新 |
| `lucide-vue-next` | `0.562.0` | 圖示 | 提供導覽、檔案操作、掃描和任務狀態圖示 |
| `@fontsource-variable/inter` | `5.3.2` | 字型 | 將 Inter 可變字型打包至前端，瀏覽器從本站載入 |
| `marked` | `15.0.12` | 模型卡 | 將模型說明的 Markdown 轉為 HTML |
| `dompurify` | `3.5.1` | 模型卡 | 在顯示前清理 marked 產生的 HTML |
| `@noble/hashes` | `2.5.1` | 上傳校驗 | 瀏覽器無法使用 Web Crypto 時，提供分段 SHA-256 計算 |
| `vite` | `7.3.8` | 建置 | 打包正式版靜態資源，開發時將 `/api` 代理到本機 8090 |
| `@vitejs/plugin-vue` | `6.1.2` | 建置 | 讓 Vite 編譯 Vue 單檔元件與範本 |
| `prettier` | `3.10.3` | 開發 | 統一前端原始碼排版 |
| `playwright-core` | `1.60.0` | 測試 | 以 Chromium 測試登入視窗、語言、主題、手機畫面及逾時復原。瀏覽器需另裝 |

## 維運與除錯

### 資料放在哪裡

| 位置或設定 | 用途與容量規劃 |
| --- | --- |
| `var/pg/`、`DATABASE_URL` | 預設由 pgserver 管理本機 PostgreSQL。若指定外部 PostgreSQL，網站會改用該連線。主機和容器不可同時啟動同一份資料目錄 |
| `var/objects/`、`var/uploads/`、`var/datasets/` | 保存本機託管版本、自訂本機上傳位置及私人資料集。`HUB_MAX_GIB=50` 限制單檔大小，總容量另受磁碟空間限制 |
| `var/cache/`、`CACHE_GIB` | 暫存非本機託管版本，預設快取上限 128 GiB。另預留上傳分段、模型副本及訓練輸出空間 |
| `var/sources/`、NAS 與外部工作目錄 | 索引保留來源檔案的位置。請另外備份原始權重及外部引擎的資料 |
| `clamav-data/` | 儲存 ClamAV 病毒碼，容器重建後繼續使用 |

`docker compose down` 會停止服務，保留主機掛載的資料。建立快照前先完成工作和上傳草稿並暫停寫入。快照包含密碼雜湊及私人內容，請限制存取。詳見[備份與還原](docs/operations.md#備份及還原)。

### 診斷常見問題

```bash
docker compose ps -a
docker compose logs --tail 100 web scanner
curl -fsS http://127.0.0.1:8090/api/health
curl -fsS http://127.0.0.1:8090/api/services
```

| 現象 | 檢查方式 |
| --- | --- |
| 網站正常，但外部服務離線 | `/api/health` 只檢查網站和資料庫。「服務狀態」與 `/api/services` 顯示背景探測結果，每輪完成後等 15 秒，單次探測超過 3 秒會顯示逾時 |
| 模型一直等待掃描 | 檢查 `scanner` 日誌、病毒碼初始化結果及來源連線。來源恢復後更新索引，必要時從模型頁選「優先掃描」 |
| GPU 任務持續排隊 | 確認 GPU 附加檔已載入、三個外部服務可達、共享目錄權限正確，並查看其他任務和已載入的 Ollama 模型 |
| 網站無法寫入資料 | 執行 `stat -c '%u %g' var` 核對目錄擁有者。讓 `APP_UID` 和 `APP_GID` 符合部署所需的身分，預設皆為 1000，變更後重新建置 |
| 管理員無法登入 | 確認 `ADMIN_PASSWORD` 非空，更新 `.env` 後重新執行 `./start.sh`。使用 HTTP 測試時，請確認未啟用僅供 HTTPS 的 Cookie |

## 開發與測試

從專案根目錄執行。直接開發使用 Python 3.12、Node.js 22 和 npm。前端安裝請使用 `npm ci`，讓依賴與鎖定檔一致。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
.venv/bin/ruff check --select F hub tests
npm --prefix ui ci
npm --prefix ui run build
```

`npm --prefix ui run dev` 可啟動 Vite 開發伺服器。後端測試使用獨立的暫存 PostgreSQL 及模擬服務。瀏覽器測試需先啟動網站，並在開發機安裝相容的 Chromium。

```bash
./ui/node_modules/.bin/playwright-core install chromium
node tests/interface.mjs
```

可用 `NEURALFORGE_URL` 指定測試網址，預設為 `http://127.0.0.1:8090/`。測試會在瀏覽器模擬一次服務查詢逾時。實機 GPU 訓練、顯示記憶體需求與 NAS 斷線復原仍需在部署環境驗證。
