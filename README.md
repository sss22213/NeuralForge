# <img src="ui/src/neuralforge.svg" width="36" alt=""> NeuralForge

NeuralForge 是可自行部署的小型 AI 模型託管平台。你可以把本機或 NAS 上的模型目錄加入清單，管理模型卡和版本，再從同一個模型頁啟動 LoRA 微調、合併、評測或推論。

**只需 Docker Compose 就能使用模型託管功能。** GPU 訓練與推論由另外部署的 Heretic、LoRA Forge 和 Ollama 提供。新安裝預設只開放本機連線，不會建立範例模型。

[快速啟動](#快速啟動) · [管理員指南](docs/admin-guide.md) · [訓練與生成參數](docs/gpu-options.md) · [維運與備份](docs/operations.md)

## 主要功能

| 功能 | 可以做什麼 |
| --- | --- |
| 模型探索與社群 | 搜尋公開模型、依格式與任務篩選、追蹤作者、按讚、收藏及討論 |
| 模型託管 | 上傳 Safetensors、LoRA 或 GGUF，管理版本、模型卡、授權、底模關聯與公開範圍 |
| 多來源索引 | 自動列出本機、NAS、訓練輸出目錄和指定 Hugging Face 儲存庫的模型，無須逐一匯入 |
| 儲存與搬移 | 設定多個上傳位置，將單一模型搬到其他可寫來源，驗證副本後再依選擇保留或移除原檔 |
| 任務中心 | 提交訓練與生成工作、套用範本、查看參數、進度、日誌和產物 |
| Ollama 管理 | 管理員可下載、複製、載入、釋放與刪除標籤。作者可從模型頁匯入相容版本 |
| 個人偏好 | 繁體中文、簡體中文、英文、日文，以及深色與淺色主題 |

## 快速啟動

準備一台已安裝 Git、Docker Engine 和 Docker Compose v2 的 Linux 主機。容器內含前端、FastAPI、PostgreSQL 與背景工作程序，另由 ClamAV 容器提供檔案掃描。

### 1. 取得程式

```bash
git clone https://github.com/sss22213/NeuralForge.git model_webui
cd model_webui
cp -n .env.example .env
chmod 600 .env
```

### 2. 設定帳號

用文字編輯器開啟本機的 `.env`，設定 `ADMIN_USERNAME` 和 `ADMIN_PASSWORD`。密碼長度為 8 至 256 個字元，留空會停用管理員登入。需要限制新帳號註冊時，請同時設定 `HUB_INVITE`。

**只在本機填寫密碼與權杖。** 請勿將憑證寫入 `.env.example`、Compose 檔、問題回報或螢幕截圖。檢查設定時可用 `docker compose config --quiet`，避免輸出完整環境變數。

### 3. 啟動並檢查

```bash
./start.sh
docker compose ps -a
curl -fsS http://127.0.0.1:8090/api/health
```

開啟 [NeuralForge](http://127.0.0.1:8090)。啟動腳本會用 Docker Compose 建置網站、等待健康檢查，再啟動掃描器。也可直接執行 `docker compose up -d --build`。

| 容器 | 正常狀態 |
| --- | --- |
| `web` | 顯示 `healthy`，健康檢查回傳 `{"status":"ok"}` |
| `signatures` | 首次初始化病毒碼後結束，顯示 `Exited (0)` 屬正常情況 |
| `scanner` | 載入病毒碼時顯示 `starting`，就緒後為 `healthy`。期間仍可瀏覽網站 |

## 加入第一個模型

1. **上傳新模型**。登入後按「上傳模型」，選取檔案並填寫模型資訊。若已有模型目錄，可直接使用下一步的索引方式。
2. **索引現有目錄**。將模型放在 `var/sources/` 下的獨立子目錄，進入「管理設定 → 模型來源」查看本機清單。可新增其他來源或按「更新索引」。索引會保留原檔位置。
3. **確認掃描結果**。到「我的模型」開啟版本。檔案通過 ClamAV、格式與完整性檢查後才能公開、下載或派工。新版本預設私有，作者選擇公開後才會出現在探索頁。
4. **選用訓練服務**。在完整底模頁按「訓練與生成 → LoRA 微調」。產生 Adapter 後，從該版本選「合併 LoRA」，確認原始底模與產物位置。

模型行為掃描需另設 `BEHAVIOR_JUDGE`。結果只供閱讀，不會更改可見性、下載、訓練或排名。檔案掃描採分段比對，仍有跨區塊特徵及整檔解析限制。

## 選用服務

在 `.env` 的 `COMPOSE_FILE` 加入需要的附加檔，設定相應變數後重新執行 `./start.sh`。以下是 Linux 主機同時啟用三項功能的範例。

```dotenv
COMPOSE_FILE=compose.yaml:compose.lan.yaml:compose.gpu.yaml:compose.nas.yaml
```

| 附加檔 | 啟用前要準備的項目 |
| --- | --- |
| [區網存取](compose.lan.yaml) | `LAN_IP` 填入主機實際擁有的區網位址。`PORT` 預設為 8090 |
| [GPU 與 Ollama](compose.gpu.yaml) | 設定 `GPU_ENABLED=1`，確認服務網址與共享工作目錄。附加檔不會安裝或啟動外部引擎 |
| [異地 NAS](compose.nas.yaml) | 主機先掛載 SMB 或 NFS，設定 `NAS_ROOT`、`NAS_SOURCE` 和對應 `.hub-id` 內容的 `NAS_MARKER` |

### 訓練與推論

| 外部服務 | 預設連接埠 | 用途 |
| --- | ---: | --- |
| Heretic | 8000 | 模型處理、LoRA 合併、能力評測、轉換並匯入 Ollama |
| LoRA Forge | 6003 | LoRA 微調、生成與組建訓練資料 |
| Ollama | 11434 | 模型標籤管理、本機試聊與推論 |

七種任務共提供 131 個設定欄位，包含條件式選項和不同任務共用的參數。詳見[操作流程與原生欄位索引](docs/gpu-options.md)。網站會分別探測外部服務，在「服務狀態」顯示就緒、忙碌、離線或逾時。可從 `GET /api/services` 讀取最近結果。

### 資料與存取

- `var/` 保存本機資料庫、模型、資料集及工作檔。`clamav-data/` 保存病毒碼。執行 `docker compose down` 後這些主機目錄仍會保留。
- 索引來源的原始權重要另外備份。請參閱[掛載、備份、還原與常見問題](docs/operations.md)。
- 對外提供服務前請配置 HTTPS、設定 `HTTPS_ONLY=1`，並限制外部引擎及工作目錄的存取。直接連線到引擎會繞過網站的帳號權限。

## 開發與測試

後端採用 Python 3.12、FastAPI 與 PostgreSQL，前端採用 Vue 3 和 Vite。從專案根目錄執行以下指令。前端建置使用 Node.js 22。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest -q
npm --prefix ui ci
npm --prefix ui run build
```

後端測試使用獨立的暫存 PostgreSQL 與模擬服務。網站啟動後，在已安裝 Playwright Chromium 的環境執行 `node tests/interface.mjs`，驗證訪客介面、語言、主題和逾時復原。可用 `NEURALFORGE_URL` 指定測試站。實際 GPU 訓練與 NAS 斷線復原需在部署環境另行驗證。
