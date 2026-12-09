# Classification Experiment Comparison

> Working document for training/validation comparisons. Do not populate the held-out test section during tuning or model selection.

## Run registry

| Experiment ID | Config path | Config SHA-256 | Seed | Output directory | Status | Notes |
|---|---|---|---:|---|---|---|
| A_baseline_reproduction | | | 42 | `artifacts/classification/experiments/A_baseline_reproduction/` | not run | |
| B_train_only_category_balanced | | | 42 | `artifacts/classification/experiments/B_train_only_category_balanced/` | not run | |
| C_effective_number_category_weights | | | 42 | `artifacts/classification/experiments/C_effective_number_category_weights/` | not run | |
| D1_attribute_pos_weight_cap5 | | | 42 | `artifacts/classification/experiments/D1_attribute_pos_weight_cap5/` | not run | |
| D2_attribute_asymmetric_loss | | | 42 | `artifacts/classification/experiments/D2_attribute_asymmetric_loss/` | not run | |
| E_partial_backbone_finetune_last_block | | | 42 | `artifacts/classification/experiments/E_partial_backbone_finetune_last_block/` | not run | |

## Protocol and provenance

- Dataset manifests and category scope file:
- Confirmed train/validation manifest hashes:
- Test manifest hash recorded but not opened for tuning:
- PyTorch / torchvision versions:
- GPU and VRAM:
- Command run from `ml/`:
- Config snapshot path:
- Best checkpoint path and epoch (selected by validation loss only):
- Training interrupted/resumed? If yes, document resume config/signature:
- Any deviations from the registered config:

## Validation comparison

| Experiment | Best epoch | Best val loss | Category accuracy | Category macro-F1 | Category weighted-F1 | Attribute micro-F1 | Attribute macro-F1 | Attribute mAP | Train loss at best epoch | VRAM peak allocated/reserved | Throughput | Errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---|
| A baseline reproduction | | | | | | | | | | | | |
| B category-balanced sampler | | | | | | | | | | | | |
| C effective-number category weights | | | | | | | | | | | | |
| D1 attribute positive-weight cap 5 | | | | | | | | | | | | |
| D2 asymmetric attribute loss | | | | | | | | | | | | |
| E partial backbone fine-tuning | | | | | | | | | | | | |

## Required diagnostics

### Category

- Per-class validation precision/recall/F1/support table:
- Macro-F1 and accuracy change vs A:
- Validation recall/F1 for low-training-support classes:
- Common-class regressions:
- Confusion patterns from validation predictions:

### Attributes

- Per-attribute validation precision/recall/F1/support:
- Micro/macro F1 and mAP change vs A:
- Metrics by training-positive support buckets (<50, 50-99, 100-499, >=500):
- Precision/recall tradeoff at the fixed 0.5 threshold:
- Unknown-label mask and finite-loss/gradient checks:

### GPU and runtime

- Batch size and num_workers:
- AMP/device effective:
- Peak allocated/reserved VRAM:
- Average batch time / images per second:
- OOM or non-finite loss/gradient events:
- Any batch-size change (treat as an additional confound):

## Interpretation and decision

- Hypothesis tested:
- Evidence supporting/refuting it (validation only):
- Tradeoffs and uncertainty:
- Was the only registered treatment changed?:
- Repeat seeds needed?:
- Decision: continue / reject / repeat / hold:
- Next experiment (must change only one major variable):

## Locked final test evaluation

> Leave blank until the experiment is selected using training/validation only and no further tuning is planned. Evaluate the selected checkpoint once; do not use this section to choose between experiments.

- Selected experiment/config:
- Test evaluation date/command:
- Test checkpoint:
- Category metrics:
- Attribute metrics:
- Final limitations:
