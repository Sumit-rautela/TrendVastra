# Classification Inference Readiness

## Checkpoints and validation results

No experiment is selected as the winner. The following checkpoint paths are
relative to the repository root:

| Experiment | Best checkpoint | Epoch | Best validation loss | Category accuracy / macro-F1 / weighted-F1 | Attribute micro-F1 / macro-F1 / mAP |
|---|---|---:|---:|---:|---:|
| A | `ml/artifacts/classification/experiments/A_baseline_reproduction/checkpoints/best_model.pth` | 3 | 1.820507 | 56.8728% / 31.7165% / 55.1174% | 17.2379% / 8.1756% / 6.2597% |
| C | `ml/artifacts/classification/experiments/C_effective_number_category_weights/checkpoints/best_model.pth` | 7 | 1.710568 | 58.1404% / 31.0379% / 56.3571% | 17.6830% / 8.7065% / 6.4630% |
| D1 | `ml/artifacts/classification/experiments/D1_attribute_pos_weight_cap5/checkpoints/best_model.pth` | 3 | 1.732585 | 56.8728% / 31.7183% / 55.1178% | 23.8312% / 7.1819% / 6.6580% |

These are validation results, not test-set results. Each best checkpoint loaded
with `weights_only=True`, and `ClassificationService.load()` reconstructed the
model successfully. Each has a training configuration, model configuration,
and category/attribute/training-scope label maps. The maps match the checkpoint:
46 supported categories and 1,000 attributes. A synthetic in-memory image
inference smoke check returned category and attribute confidence scores for
each checkpoint.

## Inference capability

The existing model and service can load a checkpoint, accept image bytes,
convert to RGB, resize to the checkpoint's 224-pixel input size, and apply
ImageNet normalization. The model computes 46 category logits and 1,000
attribute logits. The service returns softmax category confidences and sigmoid
attribute confidences; category names come from the supported-category scope,
and attribute names come from the checkpoint labels.

The response includes the top five categories and only attributes meeting the
configured confidence threshold (0.5 by default). It does not expose scores
for every below-threshold attribute. The image endpoint validates allowed
formats, file size, and image dimensions.

## Existing API and integration

- FastAPI already exposes `POST /api/v1/classification/predict` with multipart
  field `file`; it returns the predicted category, top categories, thresholded
  attributes, confidence values, tags, and warnings.
- The FastAPI lifespan loads the configured checkpoint at startup. If it is
  unavailable, prediction returns HTTP 503.
- `GET /health` currently reports `healthy` independently of model-load status;
  treat it as liveness, not inference readiness.
- The inspected working tree also contains an Express proxy at
  `POST /api/ml/classification/predict`, multipart field `image`, which forwards
  to the FastAPI `file` field. It is JWT- and admin-protected. Its route/app
  files are currently uncommitted or modified; they were inspected but not
  changed.

## Blockers and next steps

1. The default `CLASSIFICATION_CHECKPOINT` points to
   `ml/artifacts/classification/checkpoints/best_model.pth`, which is absent.
   The three experiment checkpoints are available at the paths above. An
   operator must explicitly choose and configure one; this audit does not pick
   a winner or change configuration.
2. `ml/artifacts/classification/label_maps/trendvastra_mapping.json` exists, but
   its category, gender, color, and style maps are empty. Readable DeepFashion
   predictions work, but `trendvastra_tags` remain null until mappings are
   verified. DeepFashion category indices must not be treated as MySQL IDs.
3. If production monitoring needs readiness, add a model-aware readiness
   signal rather than relying on the current liveness-only `/health`.
4. Confirm the intended authorized callers and multipart contract, then
   configure the selected checkpoint and run an integration smoke test through
   the existing proxy. If consumers need all 1,000 attribute scores, extend the
   response contract deliberately instead of duplicating the endpoint.

No training, fine-tuning, test-set evaluation, checkpoint/configuration
modification, or API/source-code modification was performed for this report.
