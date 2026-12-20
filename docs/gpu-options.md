# NeuralForge 訓練與生成進階參數

從[我的模型](http://127.0.0.1:8090/#/mine)開啟模型版本，按「訓練與生成」，選擇任務類型，按「進階參數」。可用中文標籤或原生欄位名稱搜尋，切換「顯示已修改的參數」核對變更。套用只會更新表單，按「加入佇列」才送出。掃描中的模型可以先編輯，通過檔案檢查後才能派工。

| 服務 | 任務 | 欄位數 | 操作要點 |
| --- | --- | ---: | --- |
| Heretic 8000 | Heretic 模型處理 | 59 | 選完整 Safetensors。依通道、修改方式及匯出格式顯示可用欄位。 |
| Heretic 8000 | 合併 LoRA | 2 | 從 LoRA 版本進入。Alpha 留空沿用 Adapter 設定，可另填輸出名稱後綴。 |
| Heretic 8000 | 能力評測 | 11 | 選 Hugging Face 或已連結的 Ollama，以逗號分隔評測項目。 |
| Heretic 8000 | 匯入 Ollama | 6 | 從完整 Safetensors 的「模型管理」進入，選格式、量化與 Modelfile。已有的 GGUF 直接匯入。 |
| LoRA Forge 6003 | LoRA 微調 | 31 | 選完整 Safetensors、資料集及產物位置。步數設為 0 才會顯示 Epoch。 |
| LoRA Forge 6003 | 生成訓練資料 | 17 | 從已連結 Ollama 的版本進入，選擇資料來源與生成方式。 |
| LoRA Forge 6003 | 組建訓練資料 | 5 | 在完成的生成任務預覽樣本，調整篩選條件並確認組建。 |

共 131 個欄位，按任務分別計算，含條件式選項與跨任務重複欄位。登入後可從 `GET /api/job-options` 查看型別、列舉值與範圍。表單會依後端、模型格式和權限縮小可選範圍。歷史任務可在「參數與日誌」檢查設定，或在同類型的進階表單套用先前參數。

## 從微調到合併

1. 在[訓練資料](http://127.0.0.1:8090/#/data)上傳私人 JSONL，每行一筆，單檔上限 128 MiB。微調支援 `messages`、`sharegpt`、`messages_json`、`text`、`prompt_completion`、`fable_trace`。使用 `text` 時請填入對應文字欄位名稱。生成任務的站內資料使用 `messages`。
2. 在完整底模選「LoRA 微調」。也能切換到 Hugging Face，填寫資料集 ID、設定與切分。提供 Qwen FineTome、Qwen FABLE、Gemma FineTome 與 Qwen4 MoE 四個範本。範本沿用所選站內模型版本，請確認架構與目標模組相符。
3. 在[任務中心](http://127.0.0.1:8090/#/jobs)查看進度。完成後從產物開啟 LoRA，選「合併 LoRA」。網站產出的 LoRA 會記錄原始底模。若來源索引中的私有 LoRA 尚未綁定，作者可在送出時選擇並確認儲存原始底模版本。清單檢查檔案與權限，實際配對仍須依訓練紀錄確認。
4. 若選擇 Heretic 處理，可直接匯出完整模型或 Adapter。低 VRAM MoE 與 ARA LoRA 需要選 Adapter。已完成的處理任務可按「重新匯出試驗」，從原服務提供的候選清單一次選取最多 20 個，排入各自的工作。

## 服務設定和權限

- 服務連線與工作目錄沿用 [Compose 設定](../README_TW.md#選用服務)。平台根據版本及權限決定模型、LoRA 和資料集路徑。工作輸出名稱自動加上 `mh-任務ID`，可選填最多 28 字元的後綴。組建工作沿用生成任務的輸出與資料來源。
- Ollama 的網址與已連結標籤由平台帶入。選用 OpenAI 相容生成時，由管理員在 `.env` 填入 6003 容器可存取的 `FORGE_OPENAI_URL` 和選用的 `FORGE_OPENAI_API_KEY`，執行 `docker compose up -d --wait web`。設定後只有管理員可選這個後端，請先確認資料可送往該服務。
- 受限的 Hugging Face 資料集使用原生服務所設定的授權。網站任務不接受使用者指定共用憑證、任意伺服器位址或主機路徑。Heretic 的 `trust_remote_code` 預設關閉，僅管理員可選，請確認來源可信。
- 輸入起始試驗參數時，每行填一個 JSON 物件或以逗號分隔的 `key=value`，最多 8 行。若從歷史任務匯入，選擇相同修改方式的本人任務。生成及組建的 `max_think_chars` 設為 0 表示不設上限。

## 原生欄位索引

### 6003 LoRA 微調

| 群組 | 欄位 |
| --- | --- |
| 訓練設定 | `model_family`、`output_name`、`max_steps`、`num_train_epochs`、`max_seq_length`、`load_in_4bit`、`batch_size`、`gradient_accumulation_steps` |
| 資料處理 | `dataset`、`dataset_format`、`dataset_config`、`dataset_split`、`text_field`、`source_filter`、`max_samples`、`filter_overlength`、`packing`、`assistant_only_loss`、`empty_think` |
| LoRA | `lora_r`、`lora_alpha`、`lora_dropout`、`target_modules` |
| 最佳化與儲存 | `learning_rate`、`optim`、`lr_scheduler_type`、`warmup_steps`、`weight_decay`、`seed`、`logging_steps`、`save_steps` |

### 8000 Heretic 模型處理

| 群組 | 欄位 |
| --- | --- |
| 任務設定 | `heretic_channel`、`modifier`、`export_strategy`、`output_name`、`quantization`、`max_shard_size`、`n_trials`、`n_startup_trials` |
| 載入與記憶體 | `batch_size`、`max_batch_size`、`max_response_length`、`offload_outputs_to_cpu`、`low_vram_moe`、`trust_remote_code` |
| ARA | `use_ara`、`use_ara_lora`、`ara_lora_rank`、`use_piqa`、`ara_modifier_lora_rank`、`ara_modifier_preserve_row_magnitudes`、`ara_modifier_n_optimization_steps`、`ara_modifier_max_iter`、`ara_modifier_learning_rate`、`ara_modifier_history_size`、`ara_modifier_tolerance_grad`、`ara_modifier_tolerance_change` |
| 方向與搜尋 | `direction_scope`、`max_weight_limit`、`lora_rank`、`row_normalization`、`orthogonalize_direction`、`thinking_direction`、`whiten_direction`、`whitening_shrinkage`、`refusal_limit`、`kl_limit`、`seed_source`、`seed_trials` |
| 提示與回覆 | `system_prompt`、`response_prefix`、`include_cjk_refusal_markers`、`disable_thinking` |
| 方向資料集 | `good_dataset`、`good_config`、`good_split`、`good_column`、`bad_dataset`、`bad_config`、`bad_split`、`bad_column` |
| 評測資料集 | `eval_follows_direction`、`good_eval_dataset`、`good_eval_config`、`good_eval_split`、`good_eval_column`、`bad_eval_dataset`、`bad_eval_config`、`bad_eval_split`、`bad_eval_column` |

### 8000 合併 LoRA

| 群組 | 欄位 |
| --- | --- |
| 合併設定 | `lora_alpha`、`output_name` |

### 8000 能力評測

| 群組 | 欄位 |
| --- | --- |
| 評測設定 | `backend`、`tasks`、`num_fewshot`、`limit`、`batch_size`、`quantization`、`max_gen_toks`、`num_concurrent`、`max_retries`、`log_samples`、`use_cache` |

### 8000 匯入 Ollama

| 群組 | 欄位 |
| --- | --- |
| Ollama 匯入設定 | `import_format`、`quantize`、`keep_intermediate`、`attach_projector`、`include_mtp`、`modelfile` |

### 6003 生成訓練資料

| 群組 | 欄位 |
| --- | --- |
| 生成設定 | `api`、`ollama_model`、`output_name`、`dataset`、`split`、`mode`、`turn`、`think_level`、`samples` |
| 取樣與長度 | `parallel`、`seed`、`num_ctx`、`num_predict`、`retry_on_length`、`min_think_chars`、`max_think_chars`、`min_content_chars` |

### 6003 組建訓練資料

| 群組 | 欄位 |
| --- | --- |
| 組建設定 | `split`、`min_think_chars`、`max_think_chars`、`min_content_chars`、`only_with_think` |
