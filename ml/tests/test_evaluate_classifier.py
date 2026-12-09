from scripts.evaluate_classifier import (
    calculate_attribute_metrics,
    calculate_category_metrics,
)


def test_category_macro_metrics_include_category_absent_from_targets() -> None:
    metrics = calculate_category_metrics(
        targets=[0, 1],
        predictions=[0, 1],
        category_labels=["top", "trousers", "dress"],
    )

    assert metrics["macro_precision"] == 2 / 3
    assert metrics["macro_recall"] == 2 / 3
    assert metrics["macro_f1"] == 2 / 3
    assert metrics["per_class"]["dress"] == {
        "precision": 0.0,
        "recall": 0.0,
        "f1": 0.0,
        "support": 0,
    }
    assert len(metrics["confusion_matrix"]) == 3
    assert all(len(row) == 3 for row in metrics["confusion_matrix"])


def test_attribute_macro_metrics_average_per_attribute_and_micro_flattens_known() -> None:
    target_rows = [[1.0, -1.0, 0.0]] + [
        [-1.0, -1.0, 0.0] for _ in range(8)
    ]
    probability_rows = [[0.9, 0.1, 0.8]] + [
        [0.1, 0.1, 0.8] for _ in range(8)
    ]

    metrics = calculate_attribute_metrics(
        target_rows,
        probability_rows,
        ["one_positive", "no_positives", "unknown_only"],
    )

    assert metrics["per_attribute"]["one_positive"]["f1"] == 1.0
    assert metrics["per_attribute"]["one_positive"]["average_precision"] == 1.0
    assert metrics["mean_average_precision"] == 1.0
    assert metrics["mean_average_precision_eligible_attribute_count"] == 1
    assert metrics["per_attribute"]["no_positives"]["f1"] == 0.0
    assert metrics["per_attribute"]["unknown_only"]["average_precision"] is None
    assert metrics["macro_eligible_attribute_count"] == 2
    assert metrics["macro_f1"] == 0.5
    assert metrics["micro_f1"] == 1.0
    assert metrics["attributes_below_50_test_positives"] == [
        "one_positive",
        "no_positives",
        "unknown_only",
    ]


def test_attribute_metrics_are_safe_when_no_labels_are_known() -> None:
    metrics = calculate_attribute_metrics(
        [[0.0, 0.0]],
        [[0.8, 0.2]],
        ["unknown_a", "unknown_b"],
    )

    assert metrics["macro_eligible_attribute_count"] == 0
    assert metrics["macro_precision"] == 0.0
    assert metrics["macro_recall"] == 0.0
    assert metrics["macro_f1"] == 0.0
    assert metrics["micro_f1"] == 0.0
    assert metrics["mean_average_precision"] is None
    assert metrics["per_attribute"]["unknown_a"]["known_count"] == 0
    assert metrics["per_attribute"]["unknown_a"]["unknown_count"] == 1
