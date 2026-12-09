from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean

import torch
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)
from torch.utils.data import DataLoader
from torchvision import transforms

from sklearn.metrics import average_precision_score

from app.models.mobilenet import build_multitask_model
from app.services.datasets import ManifestDataset


def calculate_category_metrics(
    targets: list[int],
    predictions: list[int],
    category_labels: list[str],
) -> dict:
    label_ids = list(range(len(category_labels)))
    per_class_precision, per_class_recall, per_class_f1, _ = (
        precision_recall_fscore_support(
            targets,
            predictions,
            labels=label_ids,
            average=None,
            zero_division=0,
        )
    )
    macro_precision, macro_recall, macro_f1, _ = precision_recall_fscore_support(
        targets,
        predictions,
        labels=label_ids,
        average="macro",
        zero_division=0,
    )

    return {
        "accuracy": float(accuracy_score(targets, predictions)),
        "macro_precision": float(macro_precision),
        "macro_recall": float(macro_recall),
        "macro_f1": float(macro_f1),
        "per_class": {
            label: {
                "precision": float(per_class_precision[index]),
                "recall": float(per_class_recall[index]),
                "f1": float(per_class_f1[index]),
                "support": sum(target == index for target in targets),
            }
            for index, label in enumerate(category_labels)
        },
        "confusion_matrix": confusion_matrix(
            targets,
            predictions,
            labels=label_ids,
        ).tolist(),
    }


def calculate_attribute_metrics(
    target_rows: list[list[float]],
    probability_rows: list[list[float]],
    attribute_labels: list[str],
    threshold: float = 0.5,
) -> dict:
    per_attribute: dict[str, dict | None] = {}
    eligible_precisions: list[float] = []
    eligible_recalls: list[float] = []
    eligible_f1_scores: list[float] = []
    average_precisions: list[float] = []
    known_targets: list[int] = []
    known_predictions: list[int] = []
    low_test_positive_support: list[str] = []
    no_positive_test_support: list[str] = []
    no_negative_test_support: list[str] = []

    for attribute_index, attribute_name in enumerate(attribute_labels):
        targets: list[int] = []
        predictions: list[int] = []
        probabilities: list[float] = []
        unknown_count = 0
        for row_index, target_row in enumerate(target_rows):
            raw_target = float(target_row[attribute_index])
            if raw_target == 0.0:
                unknown_count += 1
                continue
            targets.append(1 if raw_target == 1 else 0)
            probability = probability_rows[row_index][attribute_index]
            probabilities.append(probability)
            predictions.append(1 if probability >= threshold else 0)

        known_targets.extend(targets)
        known_predictions.extend(predictions)
        positive_count = sum(targets)
        negative_count = len(targets) - positive_count
        if positive_count < 50:
            low_test_positive_support.append(attribute_name)
        if positive_count == 0:
            no_positive_test_support.append(attribute_name)
        if negative_count == 0:
            no_negative_test_support.append(attribute_name)
        if not targets:
            per_attribute[attribute_name] = {
                "known_count": 0,
                "positive_count": 0,
                "negative_count": 0,
                "unknown_count": unknown_count,
                "precision": None,
                "recall": None,
                "f1": None,
                "average_precision": None,
                "insufficient_test_positive_support": True,
            }
            continue

        precision, recall, f1, _ = precision_recall_fscore_support(
            targets,
            predictions,
            average="binary",
            pos_label=1,
            zero_division=0,
        )
        precision = float(precision)
        recall = float(recall)
        f1 = float(f1)
        eligible_precisions.append(precision)
        eligible_recalls.append(recall)
        eligible_f1_scores.append(f1)
        average_precision = (
            float(average_precision_score(targets, probabilities))
            if positive_count and negative_count
            else None
        )
        if average_precision is not None:
            average_precisions.append(average_precision)
        per_attribute[attribute_name] = {
            "known_count": len(targets),
            "positive_count": positive_count,
            "negative_count": negative_count,
            "unknown_count": unknown_count,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "average_precision": average_precision,
            "insufficient_test_positive_support": positive_count < 50,
        }

    if known_targets:
        micro_precision, micro_recall, micro_f1, _ = precision_recall_fscore_support(
            known_targets,
            known_predictions,
            average="binary",
            pos_label=1,
            zero_division=0,
        )
        micro = {
            "precision": float(micro_precision),
            "recall": float(micro_recall),
            "f1": float(micro_f1),
        }
    else:
        micro = {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    return {
        "micro_precision": micro["precision"],
        "micro_recall": micro["recall"],
        "micro_f1": micro["f1"],
        "macro_precision": mean(eligible_precisions) if eligible_precisions else 0.0,
        "macro_recall": mean(eligible_recalls) if eligible_recalls else 0.0,
        "macro_f1": mean(eligible_f1_scores) if eligible_f1_scores else 0.0,
        "mean_average_precision": mean(average_precisions) if average_precisions else None,
        "mean_average_precision_eligible_attribute_count": len(average_precisions),
        "mean_average_precision_excluded_no_positive_count": len(no_positive_test_support),
        "mean_average_precision_excluded_no_negative_count": len(no_negative_test_support),
        "attributes_below_50_test_positives": low_test_positive_support,
        "attributes_with_no_test_positives": no_positive_test_support,
        "attributes_with_no_test_negatives": no_negative_test_support,
        "per_attribute": per_attribute,
        "macro_eligible_attribute_count": len(eligible_precisions),
    }


def evaluate(
    checkpoint_path: str,
    splits_dir: str,
    output_dir: str,
    batch_size: int = 16,
    use_bbox: bool = False,
) -> dict:
    checkpoint_file = Path(checkpoint_path)
    if not checkpoint_file.is_file():
        raise FileNotFoundError(f"Checkpoint unavailable: {checkpoint_file}")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    checkpoint = torch.load(checkpoint_file, map_location=device, weights_only=True)
    category_labels = checkpoint["category_labels"]
    attribute_labels = checkpoint["attribute_labels"]
    category_scope = checkpoint.get("category_scope")
    category_index_mapping = None
    if category_scope is not None:
        category_index_mapping = {
            int(manifest_id): int(model_index)
            for manifest_id, model_index in category_scope[
                "manifest_category_id_to_model_index"
            ].items()
        }
        if [
            item["name"] for item in category_scope["supported_categories"]
        ] != category_labels:
            raise ValueError("Checkpoint category labels do not match its training scope")
    image_size = int(checkpoint.get("input_image_size", 224))

    model = build_multitask_model(
        checkpoint.get("architecture", "mobilenet_v2"),
        len(category_labels),
        len(attribute_labels),
        pretrained=False,
    ).to(device)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()

    transform = transforms.Compose(
        [
            transforms.Resize((image_size, image_size)),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ]
    )
    test_dataset = ManifestDataset(
        str(Path(splits_dir) / "test.json"),
        len(category_labels),
        len(attribute_labels),
        transform,
        use_bbox=use_bbox,
        category_index_mapping=category_index_mapping,
    )
    loader = DataLoader(test_dataset, batch_size=batch_size, shuffle=False, num_workers=0)

    category_targets = []
    category_predictions = []
    attribute_target_rows = []
    attribute_probability_rows = []

    with torch.inference_mode():
        for images, categories, targets in loader:
            images = images.to(device)
            category_logits, attribute_logits = model(images)
            category_predictions.extend(category_logits.argmax(dim=1).cpu().tolist())
            category_targets.extend(categories.tolist())
            attribute_targets, validity_mask = targets
            attribute_probability_rows.extend(torch.sigmoid(attribute_logits).cpu().tolist())
            attribute_target_rows.extend(attribute_targets.tolist())

    category_metrics = calculate_category_metrics(
        category_targets,
        category_predictions,
        category_labels,
    )

    attribute_metrics = calculate_attribute_metrics(
        attribute_target_rows,
        attribute_probability_rows,
        attribute_labels,
    )

    metrics = {
        "dataset_split": "test",
        "category": category_metrics,
        "category_scope": (
            {
                "official_category_count": category_scope["official_category_count"],
                "supported_category_count": category_scope["supported_category_count"],
                "unsupported_categories": category_scope["unsupported_categories"],
            }
            if category_scope is not None
            else None
        ),
        "attributes": attribute_metrics,
    }

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "test_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    report = json.dumps(metrics, indent=2)
    (output / "test_report.txt").write_text(report, encoding="utf-8")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", default="./artifacts/classification/checkpoints/best_model.pth")
    parser.add_argument("--splits-dir", default="./data/splits")
    parser.add_argument("--output-dir", default="./artifacts/classification/metrics")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--use-bbox", action="store_true")
    args = parser.parse_args()
    evaluate(
        args.checkpoint,
        args.splits_dir,
        args.output_dir,
        args.batch_size,
        args.use_bbox,
    )
    print(f"Test metrics saved to: {args.output_dir}")


if __name__ == "__main__":
    main()
