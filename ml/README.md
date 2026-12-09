# TrendVastra ML Service

The ML service is an independent FastAPI application with health endpoints and
an implemented DeepFashion classification pipeline, including dataset
preparation and analysis, a multi-task model, training/evaluation scripts, and
a classification inference API. Full training is opt-in; inference requires a
valid trained checkpoint. Visual search uses CLIP and a FAISS catalogue index.
The stylist uses an optional local language model. A separate recommendation
ranking model is not implemented.

## Architecture

- FastAPI application and API routers live in `app/`.
- Configuration is loaded from environment variables with Pydantic Settings.
- `data/` holds raw, processed, and split datasets.
- `app/models/` contains classification model implementations; `artifacts/`
  holds generated model metadata and checkpoints.
- `scripts/` contains dataset inspection, preparation, analysis, training, and evaluation commands.
- `tests/` covers the service and classification pipeline.

Additional ML capabilities should add their own API router, service logic, request/response schemas, tests, scripts, and artifacts as needed.

## Requirements

Python 3.10 or newer is required. Commands below use Windows PowerShell.

## Setup

From the repository root:

```powershell
Set-Location .\ml
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` for local configuration if needed. Do not commit `.env` or put production secrets in it.

### Git and ZIP snapshot exclusions

Do not include local environments or repository internals in shared project ZIP
snapshots. The ML ignore rules exclude `.venv/`, `.git/`, `__pycache__/`,
`.pytest_cache/`, raw dataset contents under `data/raw/`, and generated
checkpoints/weights (`.pth`, `.pt`, `.ckpt`, and `.safetensors`). The same
patterns keep these files out of Git. Keep the existing `.gitkeep` placeholders
for empty data and artifact directories; do not delete the local virtual
environment or Git metadata when creating a ZIP.

## Run the service

With the virtual environment activated and the current directory set to `ml`:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

## Visual fashion search

The browser sends an image to Express `POST /api/ml/visual-search` (multipart
field `image`). Express forwards it to the internal FastAPI
`POST /api/v1/visual-search/search` (field `file`) and resolves the returned
ranked product IDs in MySQL. The public Express route is limited to 30 requests
per IP per minute per process. For production use a shared, trusted-proxy-aware
rate limiter and keep FastAPI private; the local ML server should bind to
`127.0.0.1`. The search accepts JPEG, PNG and WebP up to 5 MB.

For normal local use, start MySQL and use three PowerShell terminals from the
repository root:

```powershell
# Terminal 1: Express
Set-Location .\backend
node .\src\index.js

# Terminal 2: FastAPI
Set-Location .\ml
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 3: frontend
Set-Location .\frontend
npm run dev
```

Open `http://localhost:5173/visual-search`. Unless `ML_SERVICE_URL` is set in
the backend environment, Express uses `http://localhost:8000`. A browser
connection error can indicate that Express is not running; an Express 503 can
indicate that FastAPI or its model/index is unavailable.

## AI stylist

The authenticated browser sends `{message, conversationId}` to Express
`POST /api/ml/stylist`; `conversationId` is null for a new conversation.
Express returns `{conversationId, reply, products}` and restores recent turns
at `GET /api/ml/stylist/:conversationId`. Express reads available catalogue
records from MySQL, applies simple SQL price, gender, style and category
filters, and sends a bounded context to private FastAPI
`POST /api/v1/stylist/reply`. It checks returned IDs against that context,
re-reads current products and images, and saves successful turns. Python does
not connect to MySQL. Retrieval is SQL filtering, not semantic search.

Start MySQL, install the ML requirements, and apply the additive, idempotent
conversation migration before starting Express:

```powershell
Set-Location .\backend
npm run migrate:stylist
node .\src\index.js
```

In another terminal from the repository root, opt in to local inference:

```powershell
Set-Location .\ml
$env:STYLIST_PROVIDER = "local"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend as described above and sign in to use `/ai-stylist`.
The default model is
[Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct)
at revision `989aa7980e4cf806f80c7fef2b1adb7bc71aa306`. Its weights are
downloaded to the local Hugging Face cache on first use; no conversation or
catalogue is sent to a hosted LLM. Network access, disk space and sufficient
memory are required for the initial download/load. Configure `STYLIST_MODEL`
and `STYLIST_MODEL_REVISION` together to select a compatible local
Transformers instruct model. With no `STYLIST_PROVIDER`, requests return 503.

Only IDs selected from the supplied context are accepted; unavailable, changed
or over-budget products cause an error rather than an unverified card. The
small model may still produce inaccurate general advice or invalid responses,
which are rejected where detectable. Its free-form text is not a guarantee of
factual correctness. Conversations are limited to eight prior turns; the
rate limiter and concurrent-request guard are per Express process. Use shared
rate limiting and appropriate network isolation before production deployment.
The current catalogue does not provide per-product size options. Stylist cards
therefore link to product details but do not offer quick-add sizes until real
size data is available.

The model is OpenCLIP ViT-B-32, pretrained `laion2b_s34b_b79k`, with 512
dimensions. Its [model card and weights](https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K)
identify the license as MIT, but caution that deployed use is out of scope and
recommend task-specific testing. The checkpoint is pinned to revision
`1a25a446712ba5ee05982a381eed697ef9b435cf`. The model weights download from Hugging Face
into the user's cache on first use and must not be committed. CUDA is selected
when available; otherwise inference uses CPU. FAISS uses normalized vectors
with `IndexFlatIP` cosine similarity.

Install the requirements as described above, start MySQL and Express, then
rebuild after catalogue/image changes:

```powershell
Set-Location ..\backend
npm run export:visual-search
Set-Location ..\ml
.\.venv\Scripts\python.exe -m scripts.build_visual_search_index
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The export reads current MySQL product IDs and selects one primary image (or
the first image) per product. Python does not connect to MySQL. Only local
`/catalogue/` or `/uploads/` images served by the configured Express origin
and HTTPS images on `res.cloudinary.com` are accepted. Missing, inaccessible,
unsupported or invalid images are logged and skipped. No valid images means
the old index is retained. Catalogue images have a separate 20 MB limit.
The rebuild is an explicit local administrative
command, not a public HTTP endpoint. `--batch-size` (1–32) and `--backend-url`
can be supplied to the build command. Set `VISUAL_SEARCH_INDEX_DIR` if using
a non-default service directory and pass the same location with `--index-dir`
when rebuilding. The default generated manifest, index files and metadata live
under `ml/artifacts/visual-search/`, which is ignored by Git. A new complete
index is published atomically; the service loads it on the next search.

Check `GET /api/v1/visual-search/ready` on the private ML service for index
availability and whether the model has loaded. The model is loaded once on
the first search. An unavailable or corrupt index yields 503: rebuild it and
inspect the command logs. A missing model download requires network access to
the documented model source. The first request can take longer while the
weights load; ensure available GPU memory or use CPU where CUDA is unavailable.
For a direct local API check, use a real image path:

```powershell
curl.exe -F "image=@C:\path\to\image.jpg" http://127.0.0.1:5000/api/ml/visual-search
```

The demonstration catalogue may include DeepFashion images, which are limited
to non-commercial research/educational use. This example does not grant
commercial deployment or redistribution rights.

## Health endpoints

- `GET /` returns basic service information.
- `GET /health` is unauthenticated and reports liveness.
- `GET /ready` reports inference readiness, selected-checkpoint status, and
  label-mapping status. It returns HTTP 503 when no model loaded and HTTP 200
  when inference is available, including degraded mapping status.
- `GET /docs` exposes the development OpenAPI documentation.

Example health response:

```json
{
  "status": "healthy",
  "service": "TrendVastra ML Service",
  "version": "1.0.0"
}
```

## Tests

From `ml/`, with the virtual environment activated:

```powershell
pytest
```

## Express integration

The Express backend exposes `GET /api/ml/health`, which proxies to
`GET {ML_SERVICE_URL}/health`. Set `ML_SERVICE_URL` in the backend environment
to the service base URL (default: `http://localhost:8000`). The proxy uses a
five-second timeout and returns HTTP 503 with a generic message if the ML
service is unavailable.

## Future modules

Add each capability as a separate router and service rather than mixing business
logic into `main.py`. DeepFashion classification/tagging is implemented in Phase
2. Recommendation, visual search, and styling-assistant capabilities remain
future work; add their model dependencies only when those modules are developed.

## Phase 2: Fashion classification and auto-tagging

Run the dataset, training, evaluation, and benchmark script commands in this
section from `ml/`. From the repository root, first run `Set-Location .\ml`;
activate `.venv` when it is available.

DeepFashion is used only after the developer obtains access and accepts the
official dataset agreement. The dataset is for non-commercial research use.
Images and derived data must not be redistributed. No DeepFashion data or
trained model is asserted to be cleared for commercial deployment.

Official project: https://mmlab.ie.cuhk.edu.hk/projects/DeepFashion.html

### Dataset layout

Place the downloaded dataset under `ml/data/raw/deepfashion/` or set
`DATASET_ROOT` in `.env`:

```text
deepfashion/
  Img/
  Anno/
  Eval/
```

`Anno/` should contain `list_category_cloth.txt`,
`list_category_img.txt`, `list_attr_cloth.txt`, `list_attr_img.txt`,
and optionally `list_bbox.txt`. `Eval/` should contain
`list_eval_partition.txt`.

Inspect the dataset before preparation:

```powershell
.\.venv\Scripts\Activate.ps1
python -m scripts.inspect_dataset --dataset-root .\data\raw\deepfashion --output .\data\processed\deepfashion_inspection.json
```

The report identifies missing files, missing/corrupt images, malformed or
duplicate records, split counts, category counts, and positive/negative/unknown
attribute distributions. Unknown attribute labels (`0`) are excluded from loss
and metrics rather than converted to negative labels.

Prepare official-split manifests without duplicating images:

```powershell
python -m scripts.prepare_dataset --dataset-root .\data\raw\deepfashion --output-dir .\data\processed\deepfashion
```

The preparation script builds replacement files in a staging directory and
backs up existing manifests and label maps under `backups/<UTC timestamp>/`
before installing them. Physical image aliases with conflicting annotations
are excluded and listed in `preparation_report.json`; review those records
rather than selecting labels automatically. `category_labels.json` follows
the official category annotation order and zero-based manifest IDs. The
supported-category model output order is defined separately by the generated
training-scope mapping.

Analyze the prepared dataset before training:

```powershell
python -m scripts.analyze_dataset `
  --manifest-dir .\data\processed\deepfashion `
  --dataset-root .\data\raw\deepfashion `
  --output-dir .\data\processed\deepfashion\analysis
```

The analysis writes the full attribute distributions, a classification training
plan, and `category_training_scope.json`. The mapping retains the 50 official
categories while assigning contiguous model indices only to categories with
training examples. Current scope is 46 supported categories; Cape, Nightdress,
Shirtdress, and Sundress remain in metadata as unsupported and are not model
outputs. Do not modify the source manifests to create this scope.

### Training

Review `ml/configs/training_example.json` and confirm PyTorch can use CUDA on
the target machine. The example uses MobileNetV3-Large, 224-pixel inputs, and
a conservative batch size of 16 for a 6 GB GPU. Device `auto` selects CUDA
when available and otherwise warns and runs on CPU. The trainer maps official
manifest category IDs through `category_training_scope.json`; unknown attribute
labels remain masked from the attribute loss.

Category loss is weighted cross-entropy over contiguous supported model IDs.
Attribute loss is masked BCE-with-logits; its positive weights use only known
training labels and are clamped to `[1 / attribute_pos_weight_cap,
attribute_pos_weight_cap]`, with weight 1 for attributes without training
positives. The combined loss is
`category_loss_weight * category_loss + attribute_loss_weight * attribute_loss`.
Both task weights are configurable. The trainer uses CUDA mixed precision only
when CUDA is selected and available; it runs FP32 on CPU. Validation is
gradient-free, and the scheduler, early stopping, and best-checkpoint selection
use validation loss only. Best and last checkpoints include model, optimizer,
scheduler, epoch, effective configuration, and full category scope mappings.
The convolutional backbone uses autocast while both small prediction heads
run in FP32 to prevent scaled category-head weight-gradient overflow. Gradients
are unscaled, checked for finiteness, clipped to `gradient_clip_norm`, and
checked again before a smoke-test update. During full AMP training, detected
overflow batches are skipped by GradScaler and counted in epoch history.

Run a small, isolated smoke test from `ml/` before training. It uses at most eight train
examples by default, performs one training update and one validation batch, and
does not write checkpoints or training artifacts:

```powershell
python -m scripts.train_classifier `
  --config .\configs\training_example.json `
  --smoke-test `
  --device cpu `
  --no-pretrained
```

The CPU smoke command avoids requiring cached/downloaded pretrained weights.
For a CUDA smoke test, omit `--device cpu`; CUDA autocast and gradient scaling
are enabled only when available. This smoke-test option does not start full
training.

`training_example.json` remains the benchmark/smoke configuration. The dedicated
full-training configuration is `configs/training_full.json`; it uses batch size
16, MobileNetV3-Large, 224 px inputs, a frozen backbone, AdamW (`lr=0.001`,
`weight_decay=0.0001`), CUDA AMP when available, and seed 42. The first run
writes under `artifacts/classification/full_training_run1`, separate from
existing classification artifacts. A fresh run refuses to overwrite a
checkpoint directory containing `best_model.pth` or `last_checkpoint.pth`.

From `ml/`, start the full run only after approval:

```powershell
python -m scripts.train_classifier --config .\configs\training_full.json
```

From `ml/`, resume from the latest completed epoch after an interruption:

```powershell
python -m scripts.train_classifier --config .\configs\training_full.json --resume
```

Resume restores model, optimizer, scheduler, AMP scaler, epoch, best validation
loss, early-stopping state, and history. It rejects incompatible architecture,
labels/mapping, data paths, or training settings; `epochs` may be increased to
continue a run. Checkpoints and history are written atomically after each
completed epoch. Ctrl+C leaves the last completed-epoch checkpoint intact.

Training reads only the official train and validation manifests. Validation
runs every epoch and provides category accuracy/macro-F1, per-class support,
attribute micro/macro-F1, and per-attribute positive/negative/known/unknown
support. Unknown attributes remain masked. Scheduler, early stopping, and the
best checkpoint use validation loss only. The test manifest is not opened by
the trainer and must not be used for training or model selection. Evaluate the
test split separately only after model selection is complete.

Evaluation:

```powershell
python -m scripts.evaluate_classifier `
  --checkpoint .\artifacts\classification\full_training_run1\checkpoints\best_model.pth `
  --splits-dir .\data\processed\deepfashion `
  --output-dir .\artifacts\classification\full_training_run1\evaluation
```

Evaluation reports category and known-label attribute metrics for the official
test split only. Attribute micro metrics aggregate all known decisions.
Attribute macro metrics first calculate positive-class precision, recall, and
F1 per attribute using only known labels (`1` positive, `-1` negative), then
average across attributes that have at least one known label. An eligible
attribute with no positive examples has zero positive-class recall/F1 (and
zero precision if no positive prediction); attributes with no known labels
are excluded from the macro average and have null per-attribute metrics.
The evaluation report also includes per-class support, per-attribute test
positive support, mean average precision over attributes with both known
positive and negative examples, and the unsupported official category metadata.

### TrendVastra mappings

`artifacts/classification/label_maps/trendvastra_mapping.json` is the
configurable mapping file. Gender, color, style, and category mappings are
initially empty. DeepFashion category numbers are not MySQL category IDs.
Colour or gender predictions are not fabricated.

### Classification API

Set exactly one of `CLASSIFICATION_EXPERIMENT` (`A`, `C`, or `D1`) and
`CLASSIFICATION_CHECKPOINT` in `.env`. The experiment setting resolves to that
experiment's `best_model.pth`; the path setting supports an explicit checkpoint
path. There is no automatic fallback. With neither set, the service stays alive
but classification returns HTTP 503 and `/ready` reports `not_ready`.

Start FastAPI:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Prediction example:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/classification/predict" `
  -Method Post `
  -Form @{ file = Get-Item ".\sample.jpg" }
```

The default response preserves the thresholded `attributes` list. Add
`?include_all_attributes=true` to also receive `all_attributes`, containing a
confidence score for each of the 1,000 model attributes. The existing Express
admin proxy forwards this opt-in query parameter unchanged.

Express admin proxy:

```text
POST /api/ml/classification/predict
Authorization: existing TrendVastra JWT cookie
multipart field: image
```

This endpoint forwards to FastAPI and does not save predictions to MySQL.

### CPU, CUDA, and limitations

CPU is supported. The training configuration can set `device` to `cuda` when a
compatible NVIDIA GPU and CUDA-enabled PyTorch build are available. Install the
PyTorch CUDA build appropriate for the machine and driver instead of assuming
CUDA availability.

No trained checkpoint is included in this repository. FastAPI health remains
functional; classification prediction returns HTTP 503 until a valid checkpoint
is configured.

For the RTX 4050 Laptop GPU with 6 GB VRAM, use the isolated benchmark before
choosing a batch size:

```powershell
python -m scripts.benchmark_training `
  --config .\configs\training_example.json `
  --output-dir .\data\processed\deepfashion\benchmark `
  --batches 4 8 16 `
  --iterations 30 `
  --warmup-iterations 5
```

The measured run completed all three sizes and recommended batch size 16:
283.23 images/s at 87.4 MiB peak allocated and 134 MiB peak reserved by the
PyTorch CUDA allocator. The sampled system-wide GPU memory peak was 245 MiB.
This short measurement used the configured frozen backbone
(`fine_tune_last_backbone_blocks=0`), 224 px inputs, mixed precision, and the
actual training preprocessing and losses. It does not certify VRAM use if
backbone fine-tuning is enabled. Sampled GPU utilization was low, so timings
include a likely data-loading/preprocessing bottleneck and are not a guaranteed
full-epoch rate. Check the generated report before changing batch size; reduce
to 8 or 4 if the training configuration or available VRAM differs.
