# Controlled DeepFashion Classification Experiments

## Purpose and evidence

This plan follows the frozen-backbone MobileNetV3-Large baseline evaluated with the epoch-3 best-validation-loss checkpoint. The baseline uses 224 x 224 images, batch size 16, AdamW at 0.001, weight decay 0.0001, seed 42, inverse-square-root category weights capped at 5, masked BCE attribute loss with training-only positive weights capped at 20, and equal task-loss weights.

The error analysis motivates a small set of isolated tests:

- Category F1 is long-tailed (0.3187 macro vs 0.5463 support-weighted); the largest directional confusions include Blouse -> Tee, Skirt -> Dress, Tank -> Tee, and Top -> Tee.
- Very rare classes account for five zero-F1 supported categories, but Top has 7,270 training records and only 0.0397 test recall, so class frequency is not a sufficient explanation.
- 993 of 1,000 attributes are marked severely imbalanced; 108/314/733 have fewer than 50/100/500 training positives. Attribute precision is 0.1066 at recall 0.4262 using the existing 0.5 threshold.
- Validation loss selected epoch 3; training loss continued to fall to epoch 8. This motivates cautious backbone adaptation, not a conclusion that unfreezing will help.

Test results are used here only to define hypotheses and diagnostics. Do not select a model, loss, sampling policy, threshold, or hyperparameter using test metrics.

## Shared protocol

- Preserve the same prepared train/validation manifests, 46 supported categories, 50-category official taxonomy metadata, and 1,000 attributes. The trainer constructs train and validation datasets only; test stays excluded.
- Keep MobileNetV3-Large, pretrained weights, 224 px input, augmentations, AdamW head learning rate 0.001, weight decay 0.0001, mixed precision, loss weights 1.0/1.0, scheduler, and early stopping unchanged except for the treatment named in each experiment.
- Use seed 42 and deterministic settings for the primary comparison. If a candidate appears promising, repeat the baseline and candidate with additional matched seeds before deciding.
- Early stopping, ReduceLROnPlateau, and best-checkpoint selection continue to use validation loss. Compare validation category and attribute metrics, not test metrics.
- Keep every output directory unique. Do not resume a run under a different experiment ID or configuration.
- Category and attribute counts/weights/sampler probabilities are derived from the training split only. Validation and test sampling remain unchanged.

## Experiments

All JSON files are under `configs/experiments/`. Each run writes to `artifacts/classification/experiments/<experiment_id>/`.

| ID | Config | Single treatment vs A | Hypothesis and expected effect | Main checks |
|---|---|---|---|---|
| A | [A_baseline_reproduction.json](../configs/experiments/A_baseline_reproduction.json) | Reproduce the current training setup in a new output directory. | Establish a fresh comparison point; it is not expected to be bit-identical across library/GPU changes. | Compare validation loss and both heads' macro metrics to the historical run. |
| B | [B_train_only_category_balanced.json](../configs/experiments/B_train_only_category_balanced.json) | Replace shuffled sampling with a replacement `WeightedRandomSampler`, using inverse class-count weights from training labels. Keep baseline category loss weights. | More frequent exposure to rare classes may increase category macro-F1/recall. The unchanged inverse-square-root loss weights mean this tests sampler-on-top-of-baseline-weighting; watch for overcorrection and reduced common-class accuracy. | Per-class validation precision/recall/F1, macro-F1, accuracy, and category loss. |
| C | [C_effective_number_category_weights.json](../configs/experiments/C_effective_number_category_weights.json) | Replace inverse-square-root category weights with effective-number weights (`beta=0.9999`), normalized over present train classes and capped at 5. Sampling stays shuffled. | A smoother frequency correction may improve tail-class recall while limiting the extreme influence of very rare classes. | Per-class validation metrics, macro-F1, accuracy, category loss, and resulting train-only class weights in the checkpoint. |
| D1 | [D1_attribute_pos_weight_cap5.json](../configs/experiments/D1_attribute_pos_weight_cap5.json) | Keep masked BCE; reduce only the train-derived attribute positive-weight cap from 20 to 5. | The baseline's low precision/high recall suggests the cap may be encouraging excess positive predictions. A lower cap may improve precision, potentially at a recall cost. | Validation micro/macro F1, precision/recall, mAP, and metrics grouped by train-positive support. |
| D2 | [D2_attribute_asymmetric_loss.json](../configs/experiments/D2_attribute_asymmetric_loss.json) | Keep the baseline positive-weight cap at 20; replace masked BCE with asymmetric loss (`gamma_positive=0`, `gamma_negative=2`, negative clip 0.05). | Down-weighting easy negatives may better handle the severe multi-label imbalance while retaining the existing positive reweighting. | Validation micro/macro F1, precision/recall, mAP, low-support performance, and finite loss/gradient checks. |
| E | [E_partial_backbone_finetune_last_block.json](../configs/experiments/E_partial_backbone_finetune_last_block.json) | Unfreeze only the final MobileNetV3-Large feature block. Keep the existing 0.001 learning rate for all trainable parameters and all other settings at A. | Limited adaptation may improve fine-grained garment cues without training the full backbone. This isolates trainability from learning-rate changes; the previous GPU benchmark covered the frozen backbone only. | Validation metrics, train/validation loss gap, peak allocated/reserved VRAM, throughput, and OOM/finite-gradient status. |

D is deliberately split into D1 and D2: positive-weight strength and the loss family are separate changes. Do not combine them in the first comparison. B and C are also independent comparisons to A; do not combine sampling and alternative class weights until their separate effects are known.

## GPU and run safeguards

The existing RTX 4050 benchmark measured batch sizes 4/8/16 only with the backbone frozen at 224 px. Batch 16 was fastest in that tested configuration, so all configs retain batch 16 and do not increase it. That benchmark does not certify the fine-tuned E configuration.

Before any full E run is approved, run its existing smoke-test command and measure peak CUDA memory with the actual configuration. If it OOMs, stop; do not silently edit the config. Register a separately named batch-8 E variant and record the batch-size difference as a confound before comparing it.

Commands are run from `ml/` and are included for a later approved run; none is executed as part of this planning task:

```powershell
& .\.venv\Scripts\python.exe -m scripts.train_classifier --config .\configs\experiments\A_baseline_reproduction.json --device cuda
& .\.venv\Scripts\python.exe -m scripts.train_classifier --config .\configs\experiments\B_train_only_category_balanced.json --device cuda
& .\.venv\Scripts\python.exe -m scripts.train_classifier --config .\configs\experiments\C_effective_number_category_weights.json --device cuda
& .\.venv\Scripts\python.exe -m scripts.train_classifier --config .\configs\experiments\D1_attribute_pos_weight_cap5.json --device cuda
& .\.venv\Scripts\python.exe -m scripts.train_classifier --config .\configs\experiments\D2_attribute_asymmetric_loss.json --device cuda
& .\.venv\Scripts\python.exe -m scripts.train_classifier --config .\configs\experiments\E_partial_backbone_finetune_last_block.json --device cuda
```

For E preflight only, the command is:

```powershell
& .\.venv\Scripts\python.exe -m scripts.train_classifier --config .\configs\experiments\E_partial_backbone_finetune_last_block.json --smoke-test --device cuda
```

The smoke test performs one optimizer update on a small training subset, so it is also deferred until a training run is approved.

## Per-experiment output layout

The trainer writes to each distinct `checkpoint_dir`:

```text
artifacts/classification/experiments/<experiment_id>/
  training_config.json       # exact config plus resolved paths/device/seed
  model_config.json
  checkpoints/
    best_model.pth
    last_checkpoint.pth
  metrics/
    training_history.json
  label_maps/
    category_labels.json
    category_training_scope.json
    attribute_labels.json
```

The configuration also remains in `configs/experiments/`. Keep evaluation/comparison outputs in a separate `evaluation/` subdirectory only after the experiment's validation-selected checkpoint is fixed. Do not run test evaluation for each trial.

## Comparison policy

Use the accompanying [comparison report template](classification_experiment_comparison_template.md). For each treatment, report validation loss and category/attribute metrics at the best-validation-loss epoch, plus per-class/per-attribute support and the GPU/resource observations applicable to the change. Interpret improvements together with uncertainty for low-support classes/labels. If results are close or seed-sensitive, repeat matched seeds; do not use test results to break ties. Evaluate the ultimately selected configuration on the untouched test split only once for final reporting.

No experiment training was started while preparing this plan.
