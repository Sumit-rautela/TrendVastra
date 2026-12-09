from pathlib import Path

import torch
from torch import nn
import pytest
from torch.utils.data import DataLoader, Dataset

from scripts.train_classifier import (
    AsymmetricMultilabelLoss,
    atomic_torch_save,
    build_optimizer,
    build_resume_signature,
    compute_attribute_pos_weight,
    compute_category_class_weights,
    compute_category_sampling_weights,
    category_class_weights_from_counts,
    create_grad_scaler,
    create_training_validation_datasets,
    ensure_fresh_checkpoint_directory,
    initialize_validation_counts,
    masked_attribute_loss,
    mixed_precision_enabled,
    multitask_loss,
    restore_training_state,
    run_smoke_test,
    resolve_device,
    set_training_mode,
    validate_training_batch,
    validated_category_mapping,
    validate_resume_checkpoint,
    validate_training_config,
    validate_non_empty_splits,
    validate_training_inputs,
    update_validation_counts,
    validation_metrics_from_counts,
)


class TinyBackbone(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.features = nn.Sequential(
            nn.Sequential(nn.BatchNorm2d(1)),
            nn.Sequential(nn.BatchNorm2d(1)),
        )


class TinyTrainingModel(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.backbone = TinyBackbone()
        self.head = nn.Dropout()


class SizedDataset:
    def __init__(self, size: int) -> None:
        self.size = size

    def __len__(self) -> int:
        return self.size


class TinyBatchDataset(Dataset):
    def __init__(self) -> None:
        self.records = [
            {"category": 0, "attributes": [1, -1, 0]},
            {"category": 0, "attributes": [-1, -1, 1]},
            {"category": 1, "attributes": [-1, -1, -1]},
        ]

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, index: int):
        record = self.records[index]
        attributes = torch.tensor(record["attributes"], dtype=torch.float32)
        return (
            torch.tensor([float(index), 0.5, 1.0]),
            torch.tensor(record["category"], dtype=torch.long),
            (attributes, attributes.ne(0).float()),
        )


class TinyMultiTaskModel(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.backbone = nn.Sequential(nn.Linear(3, 4), nn.ReLU())
        self.category_head = nn.Linear(4, 2)
        self.attribute_head = nn.Linear(4, 3)

    def forward(self, inputs: torch.Tensor):
        features = self.backbone(inputs)
        return self.category_head(features), self.attribute_head(features)


@pytest.mark.parametrize(
    ("categories", "attributes", "batch_size", "epochs", "message"),
    [
        ([], ["sleeve"], 2, 1, "Category label list is empty"),
        (["top"], [], 2, 1, "Attribute label list is empty"),
        (["top"], ["sleeve"], 0, 1, "batch_size must be a positive integer"),
        (["top"], ["sleeve"], 2, 0, "epochs must be a positive integer"),
    ],
)
def test_invalid_training_inputs_raise_clear_errors(
    categories, attributes, batch_size, epochs, message
) -> None:
    with pytest.raises(ValueError, match=message):
        validate_training_inputs(categories, attributes, batch_size, epochs)


@pytest.mark.parametrize(
    ("train_size", "val_size", "split_name"),
    [(0, 1, "Training"), (1, 0, "Validation")],
)
def test_empty_splits_explain_how_to_prepare_them(
    train_size: int,
    val_size: int,
    split_name: str,
) -> None:
    with pytest.raises(
        ValueError,
        match=f"{split_name} split is empty; prepare it with",
    ):
        validate_non_empty_splits(SizedDataset(train_size), SizedDataset(val_size))


def test_training_configuration_rejects_invalid_batch_and_threshold() -> None:
    with pytest.raises(ValueError, match="batch_size must be a positive integer"):
        validate_training_config({"splits_dir": "./data", "batch_size": 0})

    with pytest.raises(ValueError, match="confidence_threshold must be between 0 and 1"):
        validate_training_config(
            {"splits_dir": "./data", "confidence_threshold": 1.1}
        )


@pytest.mark.parametrize(
    ("config", "message"),
    [
        (
            {"splits_dir": "./data", "category_sampling_strategy": "validation"},
            "category_sampling_strategy",
        ),
        (
            {"splits_dir": "./data", "category_class_weight_mode": "focal"},
            "category_class_weight_mode",
        ),
        (
            {"splits_dir": "./data", "category_class_weight_beta": 1.0},
            "category_class_weight_beta",
        ),
        (
            {"splits_dir": "./data", "attribute_loss_type": "weighted"},
            "attribute_loss_type",
        ),
        (
            {
                "splits_dir": "./data",
                "attribute_asymmetric_gamma_negative": -1.0,
            },
            "attribute_asymmetric_gamma_negative",
        ),
        (
            {
                "splits_dir": "./data",
                "attribute_asymmetric_negative_clip": 1.0,
            },
            "attribute_asymmetric_negative_clip",
        ),
        (
            {
                "splits_dir": "./data",
                "backbone_learning_rate": 1e-4,
            },
            "requires fine_tune_last_backbone_blocks",
        ),
    ],
)
def test_experiment_training_options_are_validated(config, message) -> None:
    with pytest.raises(ValueError, match=message):
        validate_training_config(config)


def test_resume_signature_allows_epoch_extension_but_guards_batch_size(tmp_path) -> None:
    signature = build_resume_signature(
        {"batch_size": 16, "epochs": 30},
        tmp_path,
        tmp_path / "scope.json",
        torch.device("cpu"),
        mixed_precision=False,
    )
    extended = build_resume_signature(
        {"batch_size": 16, "epochs": 60},
        tmp_path,
        tmp_path / "scope.json",
        torch.device("cpu"),
        mixed_precision=False,
    )
    changed_batch = build_resume_signature(
        {"batch_size": 8, "epochs": 60},
        tmp_path,
        tmp_path / "scope.json",
        torch.device("cpu"),
        mixed_precision=False,
    )

    assert signature == extended
    assert signature != changed_batch


def test_resume_signature_guards_experiment_specific_training_options(tmp_path) -> None:
    common = {
        "category_sampling_strategy": "shuffle",
        "category_class_weight_mode": "inverse_sqrt",
    }
    original = build_resume_signature(
        common,
        tmp_path,
        tmp_path / "scope.json",
        torch.device("cpu"),
        mixed_precision=False,
    )
    changed = build_resume_signature(
        {**common, "category_sampling_strategy": "class_balanced"},
        tmp_path,
        tmp_path / "scope.json",
        torch.device("cpu"),
        mixed_precision=False,
    )

    assert original != changed


def test_training_scope_keeps_unsupported_official_class_out_of_targets() -> None:
    categories = [
        {
            "name": "Top",
            "manifest_category_id": 0,
            "official_category_id": 1,
            "model_index": 0,
            "training_count": 12,
            "status": "supported",
        },
        {
            "name": "Cape",
            "manifest_category_id": 1,
            "official_category_id": 2,
            "model_index": None,
            "training_count": 0,
            "status": "unsupported",
        },
    ]
    scope = {
        "official_category_count": 2,
        "categories": categories,
        "supported_categories": [categories[0]],
        "unsupported_categories": [categories[1]],
        "manifest_category_id_to_model_index": {"0": 0},
    }

    labels, mapping = validated_category_mapping(["Top", "Cape"], scope)

    assert labels == ["Top"]
    assert mapping == {0: 0}

    scope["manifest_category_id_to_model_index"] = {"0": 0, "1": 1}
    with pytest.raises(ValueError, match="mapping does not match"):
        validated_category_mapping(["Top", "Cape"], scope)


def test_training_dataset_factory_opens_only_train_and_validation_manifests(
    tmp_path,
    monkeypatch,
) -> None:
    opened_manifests = []

    class StubManifestDataset:
        def __init__(self, manifest_path, *args, **kwargs):
            opened_manifests.append(Path(manifest_path).name)

        def __len__(self):
            return 1

    monkeypatch.setattr(
        "scripts.train_classifier.ManifestDataset",
        StubManifestDataset,
    )

    create_training_validation_datasets(
        tmp_path,
        category_count=46,
        attribute_count=1000,
        image_size=224,
        category_index_mapping={0: 0},
        use_bbox=False,
    )

    assert opened_manifests == ["train.json", "val.json"]
    assert "test.json" not in opened_manifests


def test_validation_metrics_include_macro_scores_and_per_label_support() -> None:
    counts = initialize_validation_counts(category_count=3, attribute_count=3)
    update_validation_counts(
        counts,
        category_targets=torch.tensor([0, 1]),
        category_logits=torch.tensor([[3.0, 0.0, 0.0], [3.0, 0.0, 0.0]]),
        attribute_targets=torch.tensor([[1.0, -1.0, 0.0], [-1.0, -1.0, 0.0]]),
        validity_mask=torch.tensor([[1.0, 1.0, 0.0], [1.0, 1.0, 0.0]]),
        attribute_logits=torch.tensor([[2.0, 2.0, 0.0], [2.0, -2.0, 0.0]]),
        confidence_threshold=0.5,
    )

    metrics = validation_metrics_from_counts(
        counts,
        category_labels=["top", "trousers", "dress"],
        attribute_labels=["striped", "sleeveless", "unknown"],
    )

    assert metrics["category_accuracy"] == 0.5
    assert metrics["category_macro_f1"] == pytest.approx(2 / 9)
    assert metrics["category_per_class"]["dress"]["support"] == 0
    assert metrics["category_confusion_matrix"] == [
        [1, 0, 0],
        [1, 0, 0],
        [0, 0, 0],
    ]
    assert metrics["attribute_micro_f1"] == pytest.approx(0.5)
    assert metrics["attribute_macro_f1"] == pytest.approx(1 / 3)
    assert metrics["attribute_per_label"]["striped"]["positive_support"] == 1
    assert metrics["attribute_per_label"]["unknown"]["known_support"] == 0
    assert metrics["attribute_per_label"]["unknown"]["unknown_support"] == 2


def test_checkpoint_save_and_restore_preserve_optimizer_and_epoch_state(tmp_path) -> None:
    source_model = nn.Linear(2, 1)
    source_optimizer = torch.optim.AdamW(source_model.parameters(), lr=0.01)
    source_scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(source_optimizer)
    source_scaler = create_grad_scaler(False)
    source_optimizer.zero_grad()
    source_model(torch.ones(1, 2)).sum().backward()
    source_optimizer.step()
    checkpoint_path = tmp_path / "last_checkpoint.pth"
    atomic_torch_save(
        {
            "model_state_dict": source_model.state_dict(),
            "optimizer_state_dict": source_optimizer.state_dict(),
            "scheduler_state_dict": source_scheduler.state_dict(),
            "scaler_state_dict": source_scaler.state_dict(),
            "epoch": 4,
            "best_val_loss": 0.75,
            "epochs_without_improvement": 2,
            "history": [{"epoch": 4}],
        },
        checkpoint_path,
    )

    restored_model = nn.Linear(2, 1)
    restored_optimizer = torch.optim.AdamW(restored_model.parameters(), lr=0.5)
    restored_scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        restored_optimizer
    )
    restored_scaler = create_grad_scaler(False)
    checkpoint = torch.load(checkpoint_path, weights_only=True)
    start_epoch, best_loss, stale_epochs, history = restore_training_state(
        checkpoint,
        restored_model,
        restored_optimizer,
        restored_scheduler,
        restored_scaler,
    )

    for source, restored in zip(source_model.parameters(), restored_model.parameters()):
        torch.testing.assert_close(source, restored)
    assert start_epoch == 5
    assert best_loss == 0.75
    assert stale_epochs == 2
    assert history == [{"epoch": 4}]
    assert restored_optimizer.param_groups[0]["lr"] == 0.01


def test_fresh_run_refuses_to_overwrite_an_existing_checkpoint(tmp_path) -> None:
    checkpoint_dir = tmp_path / "checkpoints"
    checkpoint_dir.mkdir()
    existing_checkpoint = checkpoint_dir / "last_checkpoint.pth"
    existing_checkpoint.write_bytes(b"existing checkpoint")

    with pytest.raises(FileExistsError, match="Use --resume"):
        ensure_fresh_checkpoint_directory(checkpoint_dir)

    assert existing_checkpoint.read_bytes() == b"existing checkpoint"


def test_fresh_run_refuses_to_overwrite_existing_run_metadata(tmp_path) -> None:
    output_dir = tmp_path / "run"
    output_dir.mkdir()
    existing_config = output_dir / "training_config.json"
    existing_config.write_text('{"seed": 42}', encoding="utf-8")

    with pytest.raises(FileExistsError, match="Use --resume"):
        ensure_fresh_checkpoint_directory(output_dir / "checkpoints")

    assert existing_config.read_text(encoding="utf-8") == '{"seed": 42}'


def test_resume_validation_rejects_training_or_label_mapping_changes() -> None:
    checkpoint = {
        "resume_signature": {"seed": 42},
        "category_labels": ["Top"],
        "official_category_labels": ["Top", "Cape"],
        "category_scope": {"mapping": {"0": 0}},
        "attribute_labels": ["striped"],
    }

    with pytest.raises(ValueError, match="configuration does not match"):
        validate_resume_checkpoint(
            checkpoint,
            {"seed": 43},
            ["Top"],
            ["Top", "Cape"],
            {"mapping": {"0": 0}},
            ["striped"],
        )


def test_frozen_backbone_batch_norm_statistics_do_not_update() -> None:
    model = TinyTrainingModel()
    set_training_mode(model, fine_tune_last_backbone_blocks=0)

    model.backbone.features(torch.ones(4, 1, 2, 2))

    for block in model.backbone.features:
        batch_norm = block[0]
        assert not batch_norm.training
        assert batch_norm.num_batches_tracked.item() == 0
    assert model.head.training


def test_fine_tuned_blocks_train_without_unfreezing_frozen_batch_norms() -> None:
    model = TinyTrainingModel()
    set_training_mode(model, fine_tune_last_backbone_blocks=1)

    model.backbone.features(torch.ones(4, 1, 2, 2))

    frozen_batch_norm = model.backbone.features[0][0]
    fine_tuned_batch_norm = model.backbone.features[1][0]
    assert not frozen_batch_norm.training
    assert frozen_batch_norm.num_batches_tracked.item() == 0
    assert fine_tuned_batch_norm.training
    assert fine_tuned_batch_norm.num_batches_tracked.item() == 1


def test_masked_attribute_loss_ignores_unknown_and_keeps_negative_known() -> None:
    criterion = nn.BCEWithLogitsLoss(reduction="none")
    targets = torch.tensor([[1.0, -1.0, 0.0]])
    validity_mask = (targets != 0).float()
    logits_with_low_unknown = torch.tensor([[0.7, -0.6, -50.0]])
    logits_with_high_unknown = torch.tensor([[0.7, -0.6, 50.0]])

    low_loss = masked_attribute_loss(
        criterion,
        logits_with_low_unknown,
        targets,
        validity_mask,
    )
    high_loss = masked_attribute_loss(
        criterion,
        logits_with_high_unknown,
        targets,
        validity_mask,
    )

    torch.testing.assert_close(low_loss, high_loss)
    assert validity_mask.tolist() == [[1.0, 1.0, 0.0]]


def test_all_unknown_attributes_produce_finite_zero_loss_and_gradients() -> None:
    logits = torch.tensor([[10.0, -10.0]], requires_grad=True)
    targets = torch.zeros_like(logits)
    mask = torch.zeros_like(logits)
    loss = masked_attribute_loss(
        nn.BCEWithLogitsLoss(reduction="none"),
        logits,
        targets,
        mask,
    )
    loss.backward()

    assert loss.item() == 0.0
    assert torch.isfinite(logits.grad).all()
    assert torch.equal(logits.grad, torch.zeros_like(logits.grad))


def test_attribute_positive_weights_use_known_train_counts_and_cap_extremes() -> None:
    dataset = TinyBatchDataset()
    dataset.records = [
        {"category": 0, "attributes": [1, -1, 1]},
        {"category": 0, "attributes": [-1, -1, 1]},
        {"category": 1, "attributes": [-1, -1, 0]},
    ]
    weights = compute_attribute_pos_weight(dataset, attribute_count=3, cap=2.0)

    assert weights.tolist() == [2.0, 1.0, 0.5]
    assert torch.isfinite(weights).all()


def test_category_class_weights_use_training_ids_after_scope_mapping() -> None:
    dataset = TinyBatchDataset()
    dataset.category_index_mapping = {0: 0, 2: 1}
    dataset.records = [
        {"category": 0, "attributes": [1]},
        {"category": 0, "attributes": [1]},
        {"category": 2, "attributes": [1]},
    ]

    weights = compute_category_class_weights(dataset, category_count=2)

    assert weights.shape == (2,)
    assert weights[1] > weights[0]
    assert torch.isfinite(weights).all()


def test_effective_number_category_weights_are_train_count_based_and_capped() -> None:
    weights = category_class_weights_from_counts(
        torch.tensor([1.0, 4.0, 0.0]),
        cap=2.0,
        weight_mode="effective_number",
        effective_number_beta=0.9,
    )
    unweighted = category_class_weights_from_counts(
        torch.tensor([1.0, 4.0, 0.0]),
        weight_mode="none",
    )

    assert weights[0] > weights[1] > 0
    assert weights[2] == 1.0
    assert weights.max() <= 2.0
    assert unweighted.tolist() == [1.0, 1.0, 1.0]
    assert torch.isfinite(weights).all()


def test_category_balanced_sampling_weights_map_only_training_categories() -> None:
    dataset = TinyBatchDataset()
    dataset.category_index_mapping = {0: 0, 2: 1}
    dataset.records = [
        {"category": 0, "attributes": [1]},
        {"category": 0, "attributes": [1]},
        {"category": 2, "attributes": [1]},
    ]

    weights = compute_category_sampling_weights(dataset, category_count=2)

    assert weights.tolist() == [0.5, 0.5, 1.0]


def test_asymmetric_attribute_loss_is_masked_and_has_finite_gradients() -> None:
    criterion = AsymmetricMultilabelLoss(
        pos_weight=torch.tensor([2.0, 1.0, 1.0]),
    )
    targets = torch.tensor([[1.0, -1.0, 0.0]])
    mask = targets.ne(0).float()
    low_unknown = torch.tensor([[0.7, -0.6, -80.0]], requires_grad=True)
    high_unknown = torch.tensor([[0.7, -0.6, 80.0]], requires_grad=True)

    low_loss = masked_attribute_loss(criterion, low_unknown, targets, mask)
    high_loss = masked_attribute_loss(criterion, high_unknown, targets, mask)
    low_loss.backward()
    high_loss.backward()

    torch.testing.assert_close(low_loss, high_loss)
    assert low_unknown.grad[0, 2].item() == 0.0
    assert high_unknown.grad[0, 2].item() == 0.0
    assert torch.isfinite(low_unknown.grad).all()
    assert torch.isfinite(high_unknown.grad).all()


def test_optimizer_uses_separate_backbone_and_head_learning_rates() -> None:
    model = TinyMultiTaskModel()
    model.backbone[0].weight.requires_grad = True
    model.backbone[0].bias.requires_grad = True

    optimizer = build_optimizer(
        model,
        learning_rate=1e-3,
        weight_decay=1e-4,
        backbone_learning_rate=1e-4,
    )

    assert [group["lr"] for group in optimizer.param_groups] == [1e-4, 1e-3]
    backbone_parameter_ids = {id(parameter) for parameter in model.backbone.parameters()}
    assert all(
        id(parameter) in backbone_parameter_ids
        for parameter in optimizer.param_groups[0]["params"]
    )
    assert all(
        id(parameter) not in backbone_parameter_ids
        for parameter in optimizer.param_groups[1]["params"]
    )


def test_multitask_loss_combination_is_configurable_and_finite() -> None:
    category_logits = torch.tensor([[2.0, 0.0]])
    category_targets = torch.tensor([0])
    attribute_logits = torch.tensor([[1.0, -1.0]])
    attribute_targets = torch.tensor([[1.0, 0.0]])
    validity_mask = torch.tensor([[1.0, 0.0]])

    total, category, attributes = multitask_loss(
        nn.CrossEntropyLoss(),
        nn.BCEWithLogitsLoss(reduction="none"),
        category_logits,
        category_targets,
        attribute_logits,
        attribute_targets,
        validity_mask,
        category_loss_weight=0.25,
        attribute_loss_weight=2.0,
    )

    torch.testing.assert_close(total, 0.25 * category + 2.0 * attributes)
    assert torch.isfinite(total)


@pytest.mark.parametrize(
    ("categories", "attributes", "mask", "error"),
    [
        (torch.tensor([2]), torch.tensor([[1.0]]), torch.tensor([[1.0]]), "Category target"),
        (torch.tensor([0]), torch.tensor([[float("nan")]]), torch.tensor([[1.0]]), "NaN"),
        (torch.tensor([0]), torch.tensor([[2.0]]), torch.tensor([[1.0]]), "only -1, 0, or 1"),
        (torch.tensor([0]), torch.tensor([[0.0]]), torch.tensor([[1.0]]), "validity mask"),
    ],
)
def test_batch_validation_rejects_invalid_targets_and_masks(
    categories, attributes, mask, error
) -> None:
    with pytest.raises(ValueError, match=error):
        validate_training_batch(
            torch.zeros((1, 3, 8, 8)),
            categories,
            attributes,
            mask,
            category_count=2,
            category_weights=torch.ones(2),
            attribute_pos_weight=torch.ones(1),
        )


def test_mixed_precision_is_disabled_on_cpu_and_enabled_for_cuda_device() -> None:
    assert not mixed_precision_enabled(True, torch.device("cpu"))
    assert mixed_precision_enabled(True, torch.device("cuda"))
    assert not mixed_precision_enabled(False, torch.device("cuda"))
    assert not create_grad_scaler(False).is_enabled()


def test_requested_unavailable_cuda_falls_back_to_cpu(monkeypatch) -> None:
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)

    with pytest.warns(RuntimeWarning, match="falling back to CPU"):
        assert resolve_device("cuda") == torch.device("cpu")
    with pytest.warns(RuntimeWarning, match="using CPU"):
        assert resolve_device("auto") == torch.device("cpu")


def test_smoke_test_runs_update_and_validation_without_writing_checkpoints() -> None:
    dataset = TinyBatchDataset()
    loader = DataLoader(dataset, batch_size=2, shuffle=False)
    model = TinyMultiTaskModel()
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
    scaler = torch.amp.GradScaler("cuda", enabled=False)
    before = [parameter.detach().clone() for parameter in model.parameters()]

    metrics = run_smoke_test(
        model=model,
        train_loader=loader,
        val_loader=loader,
        optimizer=optimizer,
        scaler=scaler,
        category_loss_function=nn.CrossEntropyLoss(),
        attribute_loss_function=nn.BCEWithLogitsLoss(reduction="none"),
        category_loss_weight=1.0,
        attribute_loss_weight=1.0,
        device=torch.device("cpu"),
        mixed_precision=False,
    )

    assert set(metrics) == {
        "train_loss",
        "train_category_loss",
        "train_attribute_loss",
        "validation_loss",
        "validation_category_loss",
        "validation_attribute_loss",
        "category_head_gradient_norm",
        "attribute_head_gradient_norm",
    }
    assert all(torch.isfinite(torch.tensor(value)) for value in metrics.values())
    assert metrics["category_head_gradient_norm"] > 0
    assert metrics["attribute_head_gradient_norm"] > 0
    assert any(
        not torch.equal(previous, current)
        for previous, current in zip(before, model.parameters())
    )
    assert all(parameter.grad is None or torch.isfinite(parameter.grad).all() for parameter in model.parameters())
