# NeuralForge 部署與維運

## 掛載與權限

修改本機 `.env` 後可用 `docker compose config --quiet` 檢查語法，再執行 `./start.sh`。附加設定範例請見 [README](../README_TW.md#選用服務)。

- 應用以 neuralforge 帳號執行。預設 UID、GID 為 1000。若沿用既有 `var/`，以 `stat -c '%u %g' var` 查詢擁有者，填入 APP_UID、APP_GID 後重建。避免同時從主機與容器開啟同一套 PostgreSQL。線上管理請使用 `docker compose exec --user neuralforge web`。
- **交換目錄** 新部署建議讓 6003 的 `/workspace/work` 對應 `model_webui/var/exchange/forge/`，並讓 8000 的 `/outputs` 對應 `model_webui/var/exchange/heretic/outputs/`。6003 需先備妥 models、datasets、outputs。既有主機沿用 FORGE_WORK 與 HERETIC_ROOT 指定的外部服務掛載。只有提交相關工作時，才在那些服務的工作目錄交換檔案。請勿直接切換執行中的訓練服務掛載。
- **異地 NAS** 先在主機掛載專用 SMB 或 NFS 目錄。設定 NAS_ROOT、NAS_SOURCE 和 NAS_MARKER。NAS_SOURCE 使用 `findmnt --nofsroot -T /掛載目錄 -no SOURCE` 的結果。管理員先建立專屬 .hub-id，其內容對應 NAS_MARKER。將 `:compose.nas.yaml` 附加至 COMPOSE_FILE，重建後在「儲存空間」檢查。掛載變更後需重新建立 web 容器。

GPU 佇列會在派工前檢查服務工作狀態。容器內缺少 `nvidia-smi` 時，無法偵測服務以外的 GPU 程序。LoRA Forge 的輸出目錄預設允許寫入，若要禁止模型搬入該目錄，可設定 `FORGE_OUTPUTS_READ_ONLY=true`。

## 服務檢查

```bash
docker compose ps -a
docker compose logs --tail 100 web scanner
curl -fsS http://127.0.0.1:8090/api/services
```

分享日誌前請移除帳號、路徑、私有模型名稱與憑證。

| 服務 | 檢查方式 |
| --- | --- |
| Heretic 8000、LoRA Forge 6003 | 查詢各自的 `/api/health`，確認執行器是否可用及主要工作是否忙碌 |
| Ollama 11434 | 確認 `/api/ps` 回傳模型清單。個別模型是否已匯入仍以任務檢查為準 |
| ClamAV | 確認掃描器可回應版本查詢 |
| 異地 NAS | 設定後驗證掛載來源、檔案系統與識別碼 |
| Hugging Face | 有設定此類來源才檢查公開模型 API，檢查不會傳送私有模型 ID 或權杖，也不代表個別模型具下載權限 |

後端為各服務獨立執行檢查，每輪完成後等 15 秒，超過 3 秒顯示逾時。網站從 `GET /api/services` 讀取快取，`/api/health` 只確認網站與資料庫。停用及未設定的服務不計入連線總數。GPU 佇列仍會在派工前另查忙碌與互斥條件。

瀏覽器查詢登入及服務狀態的等待上限為 4 秒，其他一般 API 為 12 秒，每個檔案分段上傳為 5 分鐘。後端連接 GPU 服務的建立連線上限為 2 秒，狀態讀取上限為 4 秒。生成串流、大檔傳輸與病毒掃描在背景使用較長的讀取逾時。逾時後請先查看工作或上傳草稿進度，避免重複送出。

## 備份及還原

先確認沒有進行中工作或未完成草稿，暫停新寫入。備份包含密碼雜湊、私人對話、模型與資料集。使用加密且限制存取的獨立儲存設備另存一份。以下範例先在專案的 var 內建立快照，並將快照還原到另外一個全新的目錄測試。

```bash
docker compose exec --user neuralforge web python -m hub.admin backup /app/var/backups/snapshot-01
docker compose exec --user neuralforge -e HUB_DATA=/app/var/recovery-01 -e DATABASE_URL= web python -m hub.admin restore /app/var/backups/snapshot-01
```

還原只接受可信快照與空資料庫。還原時將模型複製到本機，不保留登入工作階段及推論綁定。範例不會切換線上資料庫。備份目錄與還原目錄每次須使用新名稱。

快照會保存索引紀錄，但不會複製索引來源的原始檔案。請另行備份這些目錄。還原後索引會先標示離線，待來源重新連線後再確認清單。
