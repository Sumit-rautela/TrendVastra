# Classification Inference Readiness Fixes

## Changes

- Checkpoint selection is now explicit. Set either `CLASSIFICATION_EXPERIMENT`
  to `A`, `C`, or `D1`, or set `CLASSIFICATION_CHECKPOINT` to an explicit
  checkpoint path. Neither set means inference stays unavailable; an invalid
  selection never falls back to another run.
- `trendvastra_mapping.json` now maps each of the 46 supported category labels
  to the identical verified label. This preserves the checkpoint's label/index
  ordering and does not claim a MySQL category-ID mapping. No attribute labels
  were confidently crosswalked to TrendVastra gender, color, or style fields;
  those maps remain empty. All 1,000 source attribute labels therefore remain
  untranslated for those fields; their exact names remain in each checkpoint's
  `label_maps/attribute_labels.json`.
- `GET /health` remains the compatible liveness endpoint. New `GET /ready`
  reports service liveness, model load/checkpoint state, mapping state, and
  unmapped tag fields. Missing checkpoints yield HTTP 503; a loaded model with
  partial mappings remains inference-ready but reports `degraded`.
  Invalid or mismatched mappings are reported as `unavailable`; classification
  still returns checkpoint labels with null business tags and a warning.
- The existing prediction response is unchanged by default. Its thresholded
  `attributes` list and category confidences remain available; opt in with
  `?include_all_attributes=true` to receive all 1,000 attribute labels and
  confidence scores in `all_attributes`. The existing Express proxy forwards
  that opt-in query and rejects invalid values.

## Changed files

- `ml/app/config.py`, `ml/.env.example`, `ml/app/main.py`
- `ml/app/services/classification.py`, `ml/app/services/mapping.py`
- `ml/app/api/health.py`, `ml/app/schemas/health.py`
- `ml/app/api/classification.py`, `ml/app/schemas/classification.py`
- `ml/artifacts/classification/label_maps/trendvastra_mapping.json`
- `backend/src/routes/ml.router.js` (only the optional detailed-response query)
- `ml/README.md`, `ml/docs/classification_inference_fixes.md`
- `ml/tests/test_inference_readiness.py`, `ml/tests/test_classification_api.py`

## Verification

- A, C, and D1 checkpoint-load plus synthetic-image inference tests pass; no
  dataset split or test set is read.
- `pytest tests\test_inference_readiness.py tests\test_classification_api.py tests\test_health.py tests\test_evaluate_classifier.py`:
  30 passed.
- Python compilation, `node --check backend\src\routes\ml.router.js`, and
  `git diff --check` passed.

## Remaining limitations

- An operator must select a checkpoint before inference is enabled; no model
  winner is chosen by this change.
- Category values are readable DeepFashion labels, not database IDs.
  Gender/color/style mappings remain unavailable because there is no verified
  source-to-product-field crosswalk. Prediction still works and reports this
  partial mapping state; mapped product tags must not be persisted as if
  complete.
- The Express prediction proxy remains JWT/admin protected. No frontend or
  database integration was changed.
- The verification image was synthetic. No real product-image evaluation or
  test-set evaluation was performed.
