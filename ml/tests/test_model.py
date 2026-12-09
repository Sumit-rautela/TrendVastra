import torch
from torch import nn
from torchvision import models
import pytest

from app.models import mobilenet
from app.models.mobilenet import build_mobilenet_v2, build_multitask_model
from scripts.train_classifier import create_grad_scaler, ensure_finite_gradients, multitask_loss


def test_mobilenet_category_and_attribute_output_shapes() -> None:
    model = build_mobilenet_v2(
        category_count=46,
        attribute_count=1000,
        pretrained=False,
    )
    model.eval()

    with torch.inference_mode():
        category_logits, attribute_logits = model(torch.zeros(2, 3, 224, 224))

    assert tuple(category_logits.shape) == (2, 46)
    assert tuple(attribute_logits.shape) == (2, 1000)


def test_recommended_backbones_share_category_and_attribute_heads() -> None:
    for architecture in ("mobilenet_v3_large", "efficientnet_b0", "resnet50"):
        model = build_multitask_model(
            architecture,
            category_count=46,
            attribute_count=1000,
            pretrained=False,
        )
        model.eval()
        with torch.inference_mode():
            category_logits, attribute_logits = model(torch.zeros(1, 3, 64, 64))

        assert tuple(category_logits.shape) == (1, 46)
        assert tuple(attribute_logits.shape) == (1, 1000)


def test_pretrained_mobilenet_v3_weights_and_head_replacement(monkeypatch) -> None:
    original_constructor = models.mobilenet_v3_large
    requested = {}

    def build_without_download(*, weights):
        requested["weights"] = weights
        return original_constructor(weights=None)

    monkeypatch.setattr(mobilenet.models, "mobilenet_v3_large", build_without_download)
    model = build_multitask_model(
        "mobilenet_v3_large",
        category_count=46,
        attribute_count=1000,
        pretrained=True,
    )

    assert requested["weights"] is models.MobileNet_V3_Large_Weights.DEFAULT
    assert isinstance(model.backbone.classifier, nn.Identity)
    assert model.category_head.in_features == 960
    assert model.category_head.out_features == 46
    assert model.attribute_head.in_features == 960
    assert model.attribute_head.out_features == 1000
    assert all(not parameter.requires_grad for parameter in model.backbone.parameters())


def test_mobilenet_v3_representative_batch_has_expected_head_dimensions() -> None:
    model = build_multitask_model(
        "mobilenet_v3_large",
        category_count=46,
        attribute_count=1000,
        pretrained=False,
    ).eval()

    with torch.inference_mode():
        category_logits, attribute_logits = model(torch.zeros(2, 3, 224, 224))

    assert tuple(category_logits.shape) == (2, 46)
    assert tuple(attribute_logits.shape) == (2, 1000)


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is required to reproduce AMP overflow")
def test_amp_category_head_gradient_overflow_is_fixed_by_fp32_heads() -> None:
    inputs = torch.full((8, 1), 4.65, device="cuda")
    categories = torch.zeros(8, dtype=torch.long, device="cuda")
    category_loss = nn.CrossEntropyLoss()

    legacy_head = nn.Linear(1, 2, bias=False).cuda()
    with torch.no_grad():
        legacy_head.weight.zero_()
    legacy_optimizer = torch.optim.SGD(legacy_head.parameters(), lr=1e-3)
    legacy_scaler = create_grad_scaler(True)
    with torch.amp.autocast(device_type="cuda"):
        legacy_logits = legacy_head(inputs)
        legacy_loss = category_loss(legacy_logits, categories)
    legacy_scaler.scale(legacy_loss).backward()
    legacy_scaler.unscale_(legacy_optimizer)
    assert not torch.isfinite(legacy_head.weight.grad).all()

    model = mobilenet.MultiTaskFashionModel(
        backbone=nn.Identity(),
        feature_count=1,
        category_count=2,
        attribute_count=1,
    ).cuda()
    optimizer = torch.optim.SGD(model.parameters(), lr=1e-3)
    scaler = create_grad_scaler(True)
    attributes = torch.ones((8, 1), device="cuda")
    known_mask = torch.ones_like(attributes)
    with torch.amp.autocast(device_type="cuda"):
        category_logits, attribute_logits = model(inputs)
        combined, _, _ = multitask_loss(
            category_loss,
            nn.BCEWithLogitsLoss(reduction="none"),
            category_logits,
            categories,
            attribute_logits,
            attributes,
            known_mask,
            1.0,
            1.0,
        )
    assert category_logits.dtype == torch.float32
    assert attribute_logits.dtype == torch.float32
    scaler.scale(combined).backward()
    scaler.unscale_(optimizer)
    ensure_finite_gradients(model)
    assert torch.isfinite(model.category_head.weight.grad).all()
    assert torch.isfinite(model.attribute_head.weight.grad).all()


def test_masked_attribute_loss_unknown_labels_are_excluded() -> None:
    logits = torch.tensor([[0.0, 1.0, -1.0]])
    targets = torch.tensor([[1.0, -1.0, 0.0]])
    mask = (targets != 0).float()
    targets = torch.where(targets == 1, torch.ones_like(targets), torch.zeros_like(targets))

    losses = torch.nn.functional.binary_cross_entropy_with_logits(
        logits,
        targets,
        reduction="none",
    )
    masked_loss = (losses * mask).sum() / mask.sum()

    assert torch.isfinite(masked_loss)
