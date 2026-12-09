import json
from pathlib import Path

from scripts.train_classifier import validate_training_config


ML_ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT_CONFIG_DIR = ML_ROOT / "configs" / "experiments"


def load_config(name: str) -> dict:
    return json.loads(
        (EXPERIMENT_CONFIG_DIR / name).read_text(encoding="utf-8")
    )


def test_experiment_configs_are_valid_and_have_isolated_outputs() -> None:
    config_names = [
        "A_baseline_reproduction.json",
        "B_train_only_category_balanced.json",
        "C_effective_number_category_weights.json",
        "D1_attribute_pos_weight_cap5.json",
        "D2_attribute_asymmetric_loss.json",
        "E_partial_backbone_finetune_last_block.json",
    ]
    configs = [load_config(name) for name in config_names]
    experiment_ids = [config["experiment_id"] for config in configs]
    output_dirs = [config["checkpoint_dir"] for config in configs]
    baseline = configs[0]
    original_config = json.loads(
        (ML_ROOT / "configs" / "training_full.json").read_text(encoding="utf-8")
    )

    assert len(set(experiment_ids)) == len(configs)
    assert len(set(output_dirs)) == len(configs)
    for config in configs:
        validate_training_config(config)
        assert config["seed"] == original_config["seed"] == 42
        assert config["splits_dir"] == original_config["splits_dir"]
        assert config["category_scope_path"] == original_config["category_scope_path"]
        assert config["architecture"] == original_config["architecture"]
        assert config["image_size"] == original_config["image_size"] == 224
        assert config["batch_size"] == original_config["batch_size"] == 16
        assert config["smoke_test"] is False
        assert config["checkpoint_dir"].startswith(
            "./artifacts/classification/experiments/"
        )
        assert config["checkpoint_dir"] != original_config["checkpoint_dir"]

    treatment_differences = {
        "B_train_only_category_balanced": {"category_sampling_strategy"},
        "C_effective_number_category_weights": {"category_class_weight_mode"},
        "D1_attribute_pos_weight_cap5": {"attribute_pos_weight_cap"},
        "D2_attribute_asymmetric_loss": {"attribute_loss_type"},
        "E_partial_backbone_finetune_last_block": {
            "fine_tune_last_backbone_blocks"
        },
    }
    ignored = {"experiment_id", "checkpoint_dir"}
    for config in configs[1:]:
        differences = {
            key
            for key in baseline
            if key not in ignored and baseline[key] != config[key]
        }
        assert differences == treatment_differences[config["experiment_id"]]


def test_experiment_configs_do_not_include_test_split_as_training_input() -> None:
    for path in EXPERIMENT_CONFIG_DIR.glob("*.json"):
        config = json.loads(path.read_text(encoding="utf-8"))
        assert "test" not in config["splits_dir"].lower()
        assert "test_manifest" not in config
        assert "test_json" not in config
