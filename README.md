# <img src="ui/src/neuralforge.svg" width="36" alt=""> NeuralForge

**繁體中文** · [English](README.en.md)

NeuralForge 是自架的 AI 模型託管平台。你可以直接索引本機或 NAS 上的模型，管理版本與授權，並決定哪些版本開放下載。接上外部運算服務後，還能從同一個底模啟動 LoRA 微調、合併權重、評測，再匯入 Ollama 試聊。

**只想管理模型？** 完成快速啟動即可。基本部署不需要 GPU，也不會下載範例模型。若已有模型目錄，直接建立索引即可保留原檔位置。

[依賴從哪裡取得](#依賴從哪裡取得) · [快速啟動](#快速啟動) · [功能與操作](#功能與操作) · [訓練與生成](#訓練與生成) · [選用服務](#選用服務) · [相依套件](#相依套件) · [維運與除錯](#維運與除錯) · [開發與測試](#開發與測試)

## 依賴從哪裡取得

| 要使用的功能 | 取得位置 | 安裝方式 |
| --- | --- | --- |
| 模型託管、探索與掃描 · 8090 | [sss22213/NeuralForge](https://github.com/sss22213/NeuralForge) | 主機安裝 [Git](https://git-scm.com/install/linux)、[Docker Engine](https://docs.docker.com/engine/install/) 和 [Compose 外掛](https://docs.docker.com/compose/install/linux/)，再依下方步驟啟動 |
| 模型處理、合併、評測與轉換 · 8000 | [sss22213/Heretic-WebUI](https://github.com/sss22213/Heretic-WebUI) · [中文安裝說明](https://github.com/sss22213/Heretic-WebUI/blob/master/README.zh-TW.md) | 獨立部署該專案的 `webui` 服務，共用 `outputs/` |
| LoRA 微調、生成及組建資料 · 6003 | [sss22213/llm_lora_train_webui_unsloth](https://github.com/sss22213/llm_lora_train_webui_unsloth) · [中文安裝說明](https://github.com/sss22213/llm_lora_train_webui_unsloth/blob/main/README_TW.md) | 這是本文件所稱的 **LoRA Forge**。獨立部署其 `webui` 服務，共用 `work/` |
| 推論與模型標籤管理 · 11434 | [ollama/ollama](https://github.com/ollama/ollama) · [Linux 版](https://ollama.com/download/linux) · [Docker 版](https://docs.ollama.com/docker) | 可沿用已部署的 Ollama。需要模型時從 [Ollama 模型庫](https://ollama.com/library) 選取標籤 |
| 網站容器與掃描器 | Docker Hub 的 [Node](https://hub.docker.com/_/node)、[Python](https://hub.docker.com/_/python)、[ClamAV](https://hub.docker.com/r/clamav/clamav) | Docker 建置或啟動時自動下載。預設 PostgreSQL 由 [pgserver](https://pypi.org/project/pgserver/) 提供 |
| 網站程式庫 | [PyPI](https://pypi.org/) 和 [npm](https://docs.npmjs.com/cli/v11/commands/npm-ci/) | 由建置流程安裝。[相依套件表](#相依套件)提供各版本的下載位置 |

**要派送 GPU 任務，請先備妥 8000、6003 和 11434 三個服務。** NeuralForge 的 Compose 只連接這些服務，詳見[同機安裝步驟](#同機安裝步驟)。[sss22213/huggingface2ollama](https://github.com/sss22213/huggingface2ollama) 是獨立的模型匯入工具，NeuralForge 不依賴它。

## 快速啟動

在 Linux 主機準備 Docker Engine 與 Docker Compose v2。以下指令用 Git 下載程式、[Bash](https://www.gnu.org/software/bash/) 執行啟動腳本、[curl](https://curl.se/download.html) 檢查網站。使用 Compose 時，主機無須另外安裝 Python、Node.js、PostgreSQL 或 ClamAV。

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

需要區網或 NAS 時，可在 `.env` 中現有的 `COMPOSE_FILE` 末尾附加 `:compose.lan.yaml` 或 `:compose.nas.yaml`。只用模型託管功能可跳過以下 GPU 設定。

### 同機安裝步驟

以下指令假設三個專案放在同一台 Linux 主機的相鄰目錄。從快速啟動建立的 `model_webui/` 執行，使用 Bash。已有服務時請沿用原始目錄，直接跳到第 4 步修改路徑。

**1. 準備 GPU 與 Ollama。** 一起部署兩個原生 WebUI 時，依 LoRA Forge 的要求使用 Docker Engine 28 以上、[NVIDIA 驅動程式](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/index.html) 及 [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) 1.19 以上。依 [CDI 指南](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/cdi-support.html) 確認 `nvidia-ctk cdi list` 包含 `nvidia.com/gpu=all`，並確認 `nvidia-smi` 可用。

依 [Ollama 官方 Docker 安裝說明](https://docs.ollama.com/docker) 或 [Linux 安裝說明](https://docs.ollama.com/linux) 啟動一個 Ollama。三個容器都必須能連到它。若 Ollama 只監聽主機的 `127.0.0.1`，容器無法透過 `host.docker.internal` 存取，請依[監聽位址說明](https://docs.ollama.com/faq#how-can-i-expose-ollama-on-my-network) 設定容器可達的位址。將原生服務限制在可信網路內，避免直接對外公開。

**2. 取得兩個原生 WebUI 並建立共享目錄。** [Heretic 的 Dockerfile](https://github.com/sss22213/Heretic-WebUI/blob/master/Dockerfile) 會安裝專案內附的 Heretic 及轉換工具。[LoRA Forge 的 Dockerfile](https://github.com/sss22213/llm_lora_train_webui_unsloth/blob/main/Dockerfile) 使用 [Unsloth 映像](https://hub.docker.com/r/unsloth/unsloth)。這些執行環境由各自的容器管理。

```bash
git clone https://github.com/sss22213/Heretic-WebUI.git ../heretic
git clone https://github.com/sss22213/llm_lora_train_webui_unsloth.git ../lora-forge
mkdir -p ../heretic/outputs ../lora-forge/work/{models,datasets,outputs}
( cd ../heretic && cp -n .env.example .env && chmod 600 .env )
( cd ../lora-forge && cp -n .env.example .env && chmod 600 .env )
```

**3. 啟動兩個 API。** 每個專案使用自己的 `.env`。請先檢查 [Heretic Compose](https://github.com/sss22213/Heretic-WebUI/blob/master/docker-compose.yml) 與 [LoRA Forge Compose](https://github.com/sss22213/llm_lora_train_webui_unsloth/blob/main/docker-compose.yml) 的連接埠、掛載權限及所需憑證。以下只啟動兩個 `webui`，不需要額外啟動 JupyterLab。

```bash
( cd ../heretic && docker compose up -d --build webui )
( cd ../lora-forge && docker compose up -d --build webui )
```

**4. 設定 NeuralForge。** 在 `model_webui/.env` 中新增或更新以下項目。保留既有的 LAN 或 NAS 附加檔與其他設定。`HERETIC_ROOT` 指向包含 `outputs/` 的專案根目錄，`FORGE_WORK` 則指向 `work/` 本身。若已有安裝，請換成實際路徑。

```dotenv
COMPOSE_FILE=compose.yaml:compose.gpu.yaml
GPU_ENABLED=1
HERETIC_ROOT=../heretic
FORGE_WORK=../lora-forge/work
HERETIC_URL=http://host.docker.internal:8000
FORGE_URL=http://host.docker.internal:6003
OLLAMA_URL=http://host.docker.internal:11434
OLLAMA_CONTAINER_URL=http://host.docker.internal:11434
```

**5. 從網站容器測試連線。** 三行都出現 `OK` 表示容器能取得預期的健康資訊。這個測試不會下載模型或提交訓練任務，也不會驗證共享目錄的寫入權限。

```bash
docker compose config --quiet
./start.sh
docker compose exec -T --user neuralforge web python - <<'PYTHON'
import os
import httpx

for key, path, flag in [
    ("HERETIC_URL", "/api/health", "heretic_available"),
    ("FORGE_URL", "/api/health", "runner_available"),
    ("OLLAMA_URL", "/api/ps", "models"),
]:
    try:
        r = httpx.get(os.environ[key].rstrip("/") + path, timeout=5, trust_env=False)
        r.raise_for_status()
        data = r.json()
        ok = (isinstance(data.get(flag), list) if flag == "models"
              else data.get("status") == "ok" and data.get(flag) is True)
        print(key, "OK" if ok else "NOT READY")
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        print(key, type(exc).__name__)
PYTHON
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
- **OpenAI 相容生成**。可使用既有端點或自行部署 [vLLM](https://docs.vllm.ai/en/stable/serving/openai_compatible_server/)。管理員可設定 6003 容器能連到的 `FORGE_OPENAI_URL`，以及選用的 `FORGE_OPENAI_API_KEY`。只有管理員能選用此後端。送出前請確認資料可傳給該服務。
- **Hugging Face**。從[模型庫](https://huggingface.co/models)或[資料集目錄](https://huggingface.co/datasets)取得 ID。受限模型需先取得授權，再從[權杖設定](https://huggingface.co/settings/tokens)建立唯讀權杖，填入網站的 `HF_TOKEN`。訓練資料集的授權由各訓練服務管理。

### 區網與 NAS

- [區網附加檔](compose.lan.yaml) 會保留本機入口，並在 `LAN_IP` 指定的主機位址額外開放 `PORT`。跨網路使用時請配置 HTTPS 反向代理，再設 `HTTPS_ONLY=1` 讓登入 Cookie 只經 HTTPS 傳送。請限制外部引擎與共享目錄的直接存取。
- [NAS 附加檔](compose.nas.yaml) 需要主機先掛載 [SMB](https://ubuntu.com/server/docs/how-to/samba/mount-cifs-shares-permanently/) 或 [NFS](https://ubuntu.com/server/docs/how-to/networking/install-nfs/)。`NAS_ROOT` 是掛載後的專用絕對路徑，`NAS_SOURCE` 填入 `findmnt --nofsroot -T /掛載目錄 -no SOURCE` 的結果，`NAS_MARKER` 則要與該目錄的 `.hub-id` 內容一致。建立 `sources/` 子目錄即可作為索引來源。驗證失敗時，網站不會把指定給 NAS 的上傳改存本機。

## 相依套件

### Python 後端

[requirements.txt](requirements.txt) 固定以下 16 個直接依賴的版本。Docker 建置會安裝整份清單並執行 `pip check`。點選套件名稱可前往該版本的 PyPI 頁面查看安裝指令和發布檔案。pytest 與 Ruff 供測試及開發使用。

| 套件 | 版本 | 用途 | 在 NeuralForge 中負責的工作 |
| --- | --- | --- | --- |
| [`fastapi`](https://pypi.org/project/fastapi/0.168.3/) | `0.168.3` | 網站 API | 提供帳號、模型、檔案、任務與管理介面，並提供前端靜態檔案 |
| [`uvicorn`](https://pypi.org/project/uvicorn/0.58.0/) | `0.58.0` | 伺服器 | 在容器的 8090 埠執行 ASGI 應用程式 `hub.main:app` |
| [`pydantic`](https://pypi.org/project/pydantic/2.14.4/) | `2.14.4` | 輸入驗證 | 驗證模型卡、檔案清單、任務參數，並產生進階表單所用的欄位結構 |
| [`argon2-cffi`](https://pypi.org/project/argon2-cffi/25.1.0/) | `25.1.0` | 帳號 | 建立與比對一般使用者及管理員的密碼雜湊 |
| [`python-dotenv`](https://pypi.org/project/python-dotenv/1.2.4/) | `1.2.4` | 設定 | 直接執行 Python 時從專案根目錄讀取 `.env`。Compose 部署由容器環境提供設定 |
| [`httpx`](https://pypi.org/project/httpx/0.29.0/) | `0.29.0` | 服務通訊 | 查詢服務狀態、讀取 Hugging Face 檔案、派送任務與串流 Ollama 回應 |
| [`pgserver`](https://pypi.org/project/pgserver/0.1.4/) | `0.1.4` | 本機資料庫 | 未設定 `DATABASE_URL` 時啟動本機 PostgreSQL，資料位於 `var/pg/` |
| [`psycopg`](https://pypi.org/project/psycopg/3.3.10/) | `3.3.10` | 資料庫驅動 | 執行 SQL、交易、JSONB 讀寫及快照的 COPY 作業 |
| [`psycopg-binary`](https://pypi.org/project/psycopg-binary/3.3.10/) | `3.3.10` | 原生元件 | 提供與 psycopg 同版的預編譯 PostgreSQL 用戶端元件 |
| [`psycopg-pool`](https://pypi.org/project/psycopg-pool/3.3.4/) | `3.3.4` | 連線池 | 讓 API 與背景工作重複使用資料庫連線 |
| [`safetensors`](https://pypi.org/project/safetensors/0.8.0/) | `0.8.0` | 模型解析 | 讀取張量名稱、型別與形狀，統計參數數量 |
| [`gguf`](https://pypi.org/project/gguf/0.19.0/) | `0.19.0` | 模型解析 | 讀取 GGUF 張量及量化型別，檢查檔案結構 |
| [`numpy`](https://pypi.org/project/numpy/2.5.5/) | `2.5.5` | 陣列處理 | 支援權重讀取器的陣列操作，以及測試用的小型張量 |
| [`stream-zip`](https://pypi.org/project/stream-zip/0.0.84/) | `0.0.84` | 下載 | 將版本內檔案串流打包成 ZIP64，省去預先建立完整壓縮檔的空間 |
| [`pytest`](https://pypi.org/project/pytest/9.2.0/) | `9.2.0` | 測試 | 在隔離的 PostgreSQL 上執行 API、權限、索引、儲存與任務測試 |
| [`ruff`](https://pypi.org/project/ruff/0.17.8/) | `0.17.8` | 開發 | 檢查 Python 程式碼與格式，協助找出未定義或未使用的名稱 |

### 前端與工具

[package.json](ui/package.json) 宣告 6 個前端依賴及 4 個開發依賴。點選套件名稱可查看原始碼，點選版本可直接下載 [package-lock.json](ui/package-lock.json) 鎖定的 npm 壓縮檔。一般安裝只需執行 `npm --prefix ui ci`。正式網站只提供建置後的靜態檔案，不需執行 Node.js 伺服器。

| 套件原始碼 | 下載（.tgz） | 用途 | 在 NeuralForge 中負責的工作 |
| --- | --- | --- | --- |
| [`vue`](https://github.com/vuejs/core) | [`3.5.48`](https://registry.npmjs.org/vue/-/vue-3.5.48.tgz) | 介面 | 驅動模型清單、任務表單、對話框與即時狀態更新 |
| [`lucide-vue-next`](https://github.com/lucide-icons/lucide) | [`0.562.0`](https://registry.npmjs.org/lucide-vue-next/-/lucide-vue-next-0.562.0.tgz) | 圖示 | 提供導覽、檔案操作、掃描和任務狀態圖示 |
| [`@fontsource-variable/inter`](https://github.com/fontsource/font-files) | [`5.3.2`](https://registry.npmjs.org/@fontsource-variable/inter/-/inter-5.3.2.tgz) | 字型 | 將 Inter 可變字型打包至前端，瀏覽器從本站載入 |
| [`marked`](https://github.com/markedjs/marked) | [`15.0.12`](https://registry.npmjs.org/marked/-/marked-15.0.12.tgz) | 模型卡 | 將模型說明的 Markdown 轉為 HTML |
| [`dompurify`](https://github.com/cure53/DOMPurify) | [`3.5.1`](https://registry.npmjs.org/dompurify/-/dompurify-3.5.1.tgz) | 模型卡 | 在顯示前清理 marked 產生的 HTML |
| [`@noble/hashes`](https://github.com/paulmillr/noble-hashes) | [`2.5.1`](https://registry.npmjs.org/@noble/hashes/-/hashes-2.5.1.tgz) | 上傳校驗 | 瀏覽器無法使用 Web Crypto 時，提供分段 SHA-256 計算 |
| [`vite`](https://github.com/vitejs/vite) | [`7.3.8`](https://registry.npmjs.org/vite/-/vite-7.3.8.tgz) | 建置 | 打包正式版靜態資源，開發時將 `/api` 代理到本機 8090 |
| [`@vitejs/plugin-vue`](https://github.com/vitejs/vite-plugin-vue) | [`6.1.2`](https://registry.npmjs.org/@vitejs/plugin-vue/-/plugin-vue-6.1.2.tgz) | 建置 | 讓 Vite 編譯 Vue 單檔元件與範本 |
| [`prettier`](https://github.com/prettier/prettier) | [`3.10.3`](https://registry.npmjs.org/prettier/-/prettier-3.10.3.tgz) | 開發 | 統一前端原始碼排版 |
| [`playwright-core`](https://github.com/microsoft/playwright) | [`1.60.0`](https://registry.npmjs.org/playwright-core/-/playwright-core-1.60.0.tgz) | 測試 | 以 Chromium 測試登入視窗、語言、主題、手機畫面及逾時復原。瀏覽器需另裝 |

## 維運與除錯

### 資料放在哪裡

| 位置或設定 | 用途與容量規劃 |
| --- | --- |
| `var/pg/`、`DATABASE_URL` | 預設由 pgserver 管理本機 PostgreSQL。若指定[外部 PostgreSQL](https://www.postgresql.org/download/linux/)，網站會改用該連線。主機和容器不可同時啟動同一份資料目錄 |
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

從專案根目錄執行。在主機上開發請安裝 [Python 3.12](https://www.python.org/downloads/) 與 [pip](https://pip.pypa.io/en/stable/installation/)、[Node.js 22](https://nodejs.org/en/download)（22.12 以上）和 [npm](https://docs.npmjs.com/downloading-and-installing-node-js-and-npm)。前端安裝請使用 `npm ci`，讓依賴與鎖定檔一致。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
.venv/bin/ruff check --select F hub tests
npm --prefix ui ci
npm --prefix ui run build
```

`npm --prefix ui run dev` 可啟動 Vite 開發伺服器。後端測試使用獨立的暫存 PostgreSQL 及模擬服務。瀏覽器測試需先啟動網站，並在開發機[安裝 Playwright 對應的 Chromium](https://playwright.dev/docs/browsers)。

```bash
./ui/node_modules/.bin/playwright-core install chromium
node tests/interface.mjs
```

可用 `NEURALFORGE_URL` 指定測試網址，預設為 `http://127.0.0.1:8090/`。測試會在瀏覽器模擬一次服務查詢逾時。實機 GPU 訓練、顯示記憶體需求與 NAS 斷線復原仍需在部署環境驗證。
