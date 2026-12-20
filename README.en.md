# <img src="ui/src/neuralforge.svg" width="36" alt=""> NeuralForge

[繁體中文](README.md) · **English**

NeuralForge is a self-hosted AI model hub. Index models on local disks or a NAS, manage versions and licenses, and choose which releases to publish. Connect external compute services to fine-tune a LoRA adapter, merge it with its base, evaluate the result and try it in Ollama.

**Only need model hosting?** Start with the default Compose setup. It runs without a GPU and ships with no sample models. If you already have a model directory, index it in place to avoid copying the weights.

[Quick start](#quick-start) · [Features](#features) · [Training and generation](#training-and-generation) · [Optional services](#optional-services) · [Dependencies](#dependencies) · [Operations and troubleshooting](#operations-and-troubleshooting) · [Development and testing](#development-and-testing)

## Quick start

Use a Linux host with Docker Engine and Docker Compose v2. The commands below use Git to clone the repository, Bash to run the startup script and curl to check the site. Compose provides Python, Node.js, PostgreSQL and ClamAV.

### 1. Clone and configure

```bash
git clone https://github.com/sss22213/NeuralForge.git model_webui
cd model_webui
cp -n .env.example .env
chmod 600 .env
```

Edit the local `.env` file. For an existing installation, keep your settings and use the [template](.env.example) to identify new options.

| Setting | Behavior |
| --- | --- |
| `ADMIN_USERNAME` | Defaults to `admin`. Use 2–32 lowercase letters, digits, underscores or hyphens, starting with a letter or digit |
| `ADMIN_PASSWORD` | Set a unique password of 8–256 characters. Leaving it empty disables administrator sign-in |
| `HUB_INVITE` | Optional registration code. If empty, anyone who can reach the site can register |
| `PORT` | Defaults to `8090`. The base configuration binds only to `127.0.0.1` on the host |

Keep passwords, tokens and API keys local. Avoid sharing `.env`, expanded Compose configuration or unredacted logs.

### 2. Start the site and scanner

```bash
docker compose config --quiet
./start.sh
docker compose ps -a
curl -fsS http://127.0.0.1:8090/api/health
```

Once the health check returns `{"status":"ok"}`, open [NeuralForge](http://127.0.0.1:8090). The [startup script](start.sh) builds the site, waits for the web health check and starts the scanner. You can also run `docker compose up -d --build` directly.

| Compose service | Components and purpose | Expected state |
| --- | --- | --- |
| `web` | The [Dockerfile](Dockerfile) builds the Vue app with `node:22-bookworm`, then runs FastAPI, background workers and the default local PostgreSQL server in `python:3.12-slim` | `healthy` means the frontend is present and the database accepts queries |
| `signatures` | Uses `clamav/clamav:stable` to seed the initial virus definitions in `clamav-data/` | `Exited (0)` means the one-time setup succeeded |
| `scanner` | Uses the same ClamAV image and accepts scans at `scanner:3310` on the internal container network | Changes from `starting` to `healthy`. You can browse while it loads |

### 3. Add a first model

For models already on the host, put each model in its own folder under `var/sources/`, such as `var/sources/chat-v1/`. As an administrator, open **Admin → Model sources**, select the local source and choose **Refresh index**. For files on another computer, sign in, choose **Upload model**, select the model directory and fill in the model card.

Check scan progress under **My models**. New versions are private, so Explore may initially be empty. Once the file checks pass, the author can enter the license and publish a specific version.

## Features

### Discovery, versions and community

- **Find models.** Visitors can search public releases, filter by task, format, language, license or base model, and sort by recency, popularity, likes or downloads. Model cards show the author, tags, Markdown description, versions and file details.
- **Manage versions.** Authors can create hosted versions, download a file or a full ZIP archive, and restore an older release as a new version. Indexed models follow changes at the source. Making a repository private hides all its versions and discussions and removes associated community references.
- **Follow releases.** Members can like, bookmark, comment, follow authors, subscribe to models and organize private or shared collections. Followers and subscribers receive in-app notifications when an author publishes a version.
- **Control access and preferences.** Only the author can see private models. Administrators manage sources and storage but cannot browse another author's private repository through the site. The UI supports Traditional Chinese, Simplified Chinese, English, Japanese and light or dark themes. Guest preferences stay in the browser. Signed-in preferences follow the account.

### Uploads, indexing and moves

| Method | When to use it | What happens to the files |
| --- | --- | --- |
| Hosted upload | Let the platform manage files and releases | Upload 1–2,000 files at a time, up to 50 GiB per file by default. Each 64 MiB chunk gets a SHA-256 checksum. Resume a draft by reselecting the originals. Matching chunks are skipped |
| Directory index | Use existing local, NAS, Heretic or LoRA Forge output folders | Adding a source builds a list automatically and refreshes it roughly every minute. Files stay in place. An offline source keeps its listing with an offline status |
| Hugging Face index | Track a specific repository branch, tag or commit | Scans and downloads use the same resolved commit. The scanner stages one file at a time and downloads read from the remote again. Reserve the size of the largest file plus 1 GiB |
| Move | Redistribute storage | Administrators can move an indexed model to a writable source and choose whether to remove the originals after read-back verification. Moving a hosted repository as its author copies and verifies all versions and retains the previous copy |

**Model sources** control what appears in the index. **Upload locations** control where new uploads and training outputs go. Changing the default leaves existing models in place. See the [administrator guide in Traditional Chinese](docs/admin-guide.md).

### File checks and behavior reports

**File checks** cover paths, sizes, formats, hashes, shards and ClamAV scans. Versions must pass before publication, download or training. The scanner uses 8 MiB windows with a 64 KiB overlap, which limits detection across windows and analysis that requires the whole file.

**Model behavior checks** are optional. Set `BEHAVIOR_JUDGE` to an installed local grading model to queue 60 Chinese and English prompts after a successful runtime import. Reports include category results, uncertain judgments and ungraded responses. They have no effect on visibility, downloads, training or ranking.

## Training and generation

### Model formats and available actions

| Type | Files required | Available actions |
| --- | --- | --- |
| Safetensors | Hosting requires `config.json` and `.safetensors` weights. A full base also needs `model.safetensors` or `model.safetensors.index.json` with all shards, plus a supported tokenizer | Fine-tune LoRA, process with Heretic, serve as a merge base, evaluate or convert for import |
| LoRA adapter | Both `adapter_config.json` and `adapter_model.safetensors` at the model root | Merge with the original training base, then import the full result into Ollama |
| GGUF | At least one valid `.gguf` file, with all parts for a split model | Import directly into Ollama. Once linked, use chat, training data generation or Ollama evaluation |

The full-model check recognizes `tokenizer.json`, `tokenizer.model`, `spiece.model` or `vocab.json`. The external engine must also support the model architecture.

### From training data to chat

1. Under **Training data**, upload private JSONL with one record per line, up to 128 MiB per file. Fine-tuning supports `messages`, `sharegpt`, `messages_json`, `text`, `prompt_completion` and `fable_trace`. You can also specify a Hugging Face dataset ID, configuration and split in the job form.
2. Open a full base model and choose **Train & generate → LoRA fine-tuning**. Choose a dataset and output location, review **Advanced settings**, then select **Queue job**.
3. Track progress in **Jobs → Parameters and logs**. Open the resulting adapter and select **Merge LoRA**. NeuralForge records the training base. For a private indexed adapter with no link, the author can select and confirm the original base when submitting the merge.
4. Open the merged version and choose **Manage model → Import into Ollama**. Select a format and quantization. Once imported, try chat from the model page. The original hosted version stays in place.

Save this one-line `messages` example as `train.jsonl` to check the input format.

```json
{"messages":[{"role":"user","content":"What is LoRA?"},{"role":"assistant","content":"LoRA adapts a model by training small low-rank matrices."}]}
```

### Seven job types and advanced settings

| Service | Job | Fields | Controls and results |
| --- | --- | ---: | --- |
| LoRA Forge | LoRA fine-tuning | 31 | Set rank, alpha, dropout, target modules, sequence length, learning rate and schedule. Set `max_steps=0` to train by epoch. Produces an adapter |
| LoRA Forge | Generate training data | 17 | Sample a hosted `messages` dataset or a remote dataset. Set generation mode, parallel requests, context and length, then preview the results |
| LoRA Forge | Build training data | 5 | Select a split and filter generated records by reasoning and response length. Save accepted samples as a private dataset |
| Heretic | Model processing | 59 | Select channel, modifier, trial count, memory settings and evaluation data. Export a full model or adapter and re-export eligible trials |
| Heretic | Merge LoRA | 2 | Choose an output suffix and optionally override alpha. Leave alpha blank to use the adapter value. Produces a full model |
| Heretic | Evaluation | 11 | Choose Hugging Face or a linked Ollama runtime, tasks, few-shot examples, sample limit and caching. View results in the job |
| Heretic | Import into Ollama | 6 | Choose format, quantization, Modelfile and intermediate file retention for full Safetensors models. Existing GGUF files use direct import |

The **131 fields** count each job separately, including conditional and repeated fields. Search by native field name, show changed values only or reuse a previous job of the same type. Fine-tuning presets include Qwen FineTome, Qwen FABLE, Gemma FineTome and Qwen4 MoE. Signed-in users can inspect types, ranges and choices at `GET /api/job-options`. See the [field index in Traditional Chinese](docs/gpu-options.md).

## Optional services

Edit the single `COMPOSE_FILE` line in your local `.env` to include only the overlays you need. This example enables the GPU integration. Append `:compose.lan.yaml` or `:compose.nas.yaml` for LAN or NAS support. After configuring the corresponding variables, run `docker compose config --quiet` and `./start.sh`.

```dotenv
COMPOSE_FILE=compose.yaml:compose.gpu.yaml
GPU_ENABLED=1
```

### GPU and inference services

The [GPU overlay](compose.gpu.yaml) connects to separately deployed services. The compute host provides drivers, GPU runtime, training frameworks and GPU memory. The web container submits jobs over HTTP and exchanges files through shared directories. Engines must implement the APIs used by the [job dispatcher](hub/jobs.py).

| Service and default port | Connection setting | Shared paths or checks |
| --- | --- | --- |
| Heretic · 8000 | `HERETIC_URL` | Host `HERETIC_ROOT/outputs` must map to the engine's `/outputs`. Health check at `/api/health` |
| LoRA Forge · 6003 | `FORGE_URL` | Host `FORGE_WORK` maps to the engine's `/workspace/work` and must contain `models/`, `datasets/` and `outputs/`. Health check at `/api/health` |
| Ollama · 11434 | `OLLAMA_URL` for the site and `OLLAMA_CONTAINER_URL` for the engines | Both addresses must reach the same Ollama instance. `/api/ps` lists loaded models |

The default URLs use `http://host.docker.internal` with the corresponding port. Check connectivity from the containers and give the web service account write access to the required directories. Compose will not create missing GPU mount paths. Set `FORGE_OUTPUTS_READ_ONLY=true` to prevent moves into the LoRA Forge output folder.

**Job scheduling.** The GPU queue checks all three services before dispatch. Even a fine-tuning job can wait when another service is busy or unreachable. With `GPU_CHECK=1`, the worker also checks GPU processes if `nvidia-smi` is available inside the container. Background jobs require `HUB_WORKER=1`.

- **Ollama administration.** Search by tag, architecture or quantization, inspect loaded models and VRAM usage, and pull, copy, load, unload or delete tags. Pulling into Ollama does not publish a model to Explore. The `mh-` prefix is reserved for platform-managed models.
- **OpenAI-compatible generation.** Configure `FORGE_OPENAI_URL` with an address reachable from the LoRA Forge container and optionally set `FORGE_OPENAI_API_KEY`. Only administrators can select this backend. Confirm that the dataset may be sent to that service.
- **Hugging Face.** The site uses `HF_TOKEN` to index restricted model repositories. Training services manage their own dataset credentials.

### LAN and NAS access

- The [LAN overlay](compose.lan.yaml) keeps the loopback binding and also publishes `PORT` on the host address specified by `LAN_IP`. For network access, configure an HTTPS reverse proxy and then set `HTTPS_ONLY=1` to send session cookies over HTTPS only. Restrict direct access to external engines and shared folders.
- The [NAS overlay](compose.nas.yaml) requires a host-mounted SMB or NFS share. Set `NAS_ROOT` to the absolute path of a dedicated directory, `NAS_SOURCE` to the output of `findmnt --nofsroot -T /mount/path -no SOURCE` and `NAS_MARKER` to the contents of `.hub-id` in that directory. Create a `sources/` subdirectory for indexing. If validation fails, uploads assigned to the NAS will not silently fall back to local storage.

## Dependencies

### Python backend

[requirements.txt](requirements.txt) pins these 16 direct dependencies. The Docker build installs the entire file and runs `pip check`. Pytest and Ruff are used for testing and development.

| Package | Version | Area | Role in NeuralForge |
| --- | --- | --- | --- |
| `fastapi` | `0.168.3` | Web API | Serves account, model, file, job and admin endpoints and the built frontend |
| `uvicorn` | `0.58.0` | Server | Runs the ASGI application `hub.main:app` on container port 8090 |
| `pydantic` | `2.14.4` | Validation | Validates model cards, file lists and jobs and generates schemas for advanced controls |
| `argon2-cffi` | `25.1.0` | Accounts | Hashes and verifies member and administrator passwords |
| `python-dotenv` | `1.2.4` | Configuration | Loads the root `.env` for direct Python runs. Compose supplies settings through the container environment |
| `httpx` | `0.29.0` | HTTP client | Probes services, fetches Hugging Face files, submits jobs and streams Ollama responses |
| `pgserver` | `0.1.4` | Local database | Starts local PostgreSQL under `var/pg/` when `DATABASE_URL` is unset |
| `psycopg` | `3.3.10` | Database driver | Handles SQL, transactions, JSONB and COPY operations for snapshots |
| `psycopg-binary` | `3.3.10` | Native runtime | Provides the prebuilt PostgreSQL client implementation matching psycopg |
| `psycopg-pool` | `3.3.4` | Connection pool | Reuses database connections across API requests and workers |
| `safetensors` | `0.8.0` | Model inspection | Reads tensor names, data types and shapes to count parameters |
| `gguf` | `0.19.0` | Model inspection | Reads GGUF tensors and quantization types and checks file structure |
| `numpy` | `2.5.5` | Arrays | Supports array operations in model readers and small test tensors |
| `stream-zip` | `0.0.84` | Downloads | Streams version files as ZIP64 without storing a complete archive first |
| `pytest` | `9.2.0` | Testing | Runs API, access, indexing, storage and job tests against isolated PostgreSQL |
| `ruff` | `0.17.8` | Development | Checks and formats Python code, including undefined and unused names |

### Frontend and tooling

[package.json](ui/package.json) declares six frontend dependencies and four development dependencies. The table shows the exact versions installed by `npm ci` from [package-lock.json](ui/package-lock.json). The production site serves the compiled assets without a Node.js server.

| Package | Version | Area | Role in NeuralForge |
| --- | --- | --- | --- |
| `vue` | `3.5.48` | UI | Drives the catalog, job forms, dialogs and reactive status updates |
| `lucide-vue-next` | `0.562.0` | Icons | Provides navigation, file, scan and job status icons |
| `@fontsource-variable/inter` | `5.3.2` | Typography | Bundles the Inter variable font so browsers load it from this site |
| `marked` | `15.0.12` | Model cards | Parses Markdown descriptions into HTML |
| `dompurify` | `3.5.1` | Model cards | Sanitizes the HTML produced by marked before display |
| `@noble/hashes` | `2.5.1` | Upload checks | Computes chunk SHA-256 when Web Crypto is unavailable |
| `vite` | `7.3.8` | Build | Builds production assets and proxies `/api` to local port 8090 during development |
| `@vitejs/plugin-vue` | `6.1.2` | Build | Compiles Vue single-file components and templates in Vite |
| `prettier` | `3.10.3` | Development | Formats frontend source files |
| `playwright-core` | `1.60.0` | Testing | Drives Chromium to test sign-in UI, languages, themes, mobile layout and timeout recovery. Install the browser separately |

## Operations and troubleshooting

### Data locations

| Location or setting | Purpose and capacity planning |
| --- | --- |
| `var/pg/`, `DATABASE_URL` | By default pgserver manages local PostgreSQL. Set a connection URL to use an external PostgreSQL server. Never start the same database directory from both the host and a container |
| `var/objects/`, `var/uploads/`, `var/datasets/` | Local hosted versions, custom local upload locations and private datasets. `HUB_MAX_GIB=50` sets the per-file limit. Available disk space determines total capacity |
| `var/cache/`, `CACHE_GIB` | Local cache for hosted versions stored elsewhere, with a default limit of 128 GiB. Allow extra space for upload chunks, staged copies and training outputs |
| `var/sources/`, NAS and external work directories | Indexed files stay at their source. Back up the original weights and external engine data separately |
| `clamav-data/` | Persists ClamAV definitions across container rebuilds |

`docker compose down` stops services and leaves host-mounted data in place. Before taking a snapshot, finish pending jobs and drafts and pause writes. Snapshots contain password hashes and private data. Restrict access and see the [backup and restore instructions in Traditional Chinese](docs/operations.md#備份及還原).

### Diagnosing common issues

```bash
docker compose ps -a
docker compose logs --tail 100 web scanner
curl -fsS http://127.0.0.1:8090/api/health
curl -fsS http://127.0.0.1:8090/api/services
```

| Symptom | What to check |
| --- | --- |
| The site is healthy but an engine is offline | `/api/health` only checks the site and database. **Service status** and `/api/services` report background probes. Each probe waits 15 seconds between checks and reports a timeout after 3 seconds |
| A model is waiting for a scan | Check `scanner` logs, signature initialization and source connectivity. Refresh the index after reconnecting, then use **Prioritize scan** on the model page if needed |
| GPU jobs stay queued | Check that the GPU overlay is active, all three services are reachable and the shared directories have the required permissions. Check other jobs and loaded Ollama models |
| The web service cannot write data | Check ownership with `stat -c '%u %g' var`. Set `APP_UID` and `APP_GID` for the required identity and rebuild. Both default to 1000 |
| Administrator sign-in fails | Check that `ADMIN_PASSWORD` is set and rerun `./start.sh` after editing `.env`. For local HTTP testing, check whether cookies are restricted to HTTPS |

## Development and testing

Run these commands at the repository root. Local development uses Python 3.12, Node.js 22 and npm. Use `npm ci` to match the lockfile.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
.venv/bin/ruff check --select F hub tests
npm --prefix ui ci
npm --prefix ui run build
```

Run `npm --prefix ui run dev` for the Vite development server. Backend tests use a temporary PostgreSQL instance and simulated services. For browser tests, start the site and install a matching Chromium build on the development machine.

```bash
./ui/node_modules/.bin/playwright-core install chromium
node tests/interface.mjs
```

Set `NEURALFORGE_URL` to target a different test site. The default is `http://127.0.0.1:8090/`. The browser test simulates a service query timeout. Verify real GPU training, VRAM requirements and NAS disconnect recovery in your deployment environment.
