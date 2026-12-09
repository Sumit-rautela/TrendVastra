from typing import Literal

from pydantic import field_validator, model_validator
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "TrendVastra ML Service"
    app_version: str = "1.0.0"
    environment: str = "development"
    host: str = "0.0.0.0"
    port: int = 8000
    backend_api_url: str = "http://localhost:5000"
    ml_api_key: str = ""
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    dataset_root: str = "./data/raw/deepfashion"
    classification_experiment: Literal["A", "C", "D1"] | None = None
    classification_checkpoint: str | None = None
    classification_threshold: float = 0.5
    classification_top_k: int = 5
    classification_max_file_size: int = Field(default=5 * 1024 * 1024, gt=0)
    classification_max_image_pixels: int = Field(default=25_000_000, gt=0)
    classification_max_image_dimension: int = Field(default=10_000, gt=0)
    classification_mapping: str = "./artifacts/classification/label_maps/trendvastra_mapping.json"
    visual_search_index_dir: str = "./artifacts/visual-search"
    stylist_provider: Literal["local"] | None = None
    stylist_model: str = "Qwen/Qwen2.5-1.5B-Instruct"
    stylist_model_revision: str = "989aa7980e4cf806f80c7fef2b1adb7bc71aa306"

    @field_validator("classification_experiment", mode="before")
    @classmethod
    def normalize_classification_experiment(cls, value: str | None) -> str | None:
        return value.strip().upper() if isinstance(value, str) and value.strip() else None

    @field_validator("classification_checkpoint", mode="before")
    @classmethod
    def normalize_classification_checkpoint(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) and value.strip() else None

    @model_validator(mode="after")
    def validate_checkpoint_selection(self) -> "Settings":
        if self.classification_experiment and self.classification_checkpoint:
            raise ValueError(
                "Set either CLASSIFICATION_EXPERIMENT or CLASSIFICATION_CHECKPOINT, not both"
            )
        return self

    @property
    def resolved_classification_checkpoint(self) -> str | None:
        experiment_checkpoints = {
            "A": "./artifacts/classification/experiments/A_baseline_reproduction/checkpoints/best_model.pth",
            "C": "./artifacts/classification/experiments/C_effective_number_category_weights/checkpoints/best_model.pth",
            "D1": "./artifacts/classification/experiments/D1_attribute_pos_weight_cap5/checkpoints/best_model.pth",
        }
        if self.classification_experiment:
            return experiment_checkpoints[self.classification_experiment]
        return self.classification_checkpoint

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        return value.upper()


settings = Settings()
