from __future__ import annotations

import pickle
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image
from PIL import UnidentifiedImageError

import torch

from app.models.mobilenet import build_multitask_model
from app.services.category_scope import category_for_model_index
from app.services.mapping import (
    DEFAULT_MAPPING,
    TAG_MAPPING_FIELDS,
    LabelMappingUnavailableError,
    apply_mapping,
    load_mapping,
    validate_mapping_labels,
)


class CheckpointUnavailableError(RuntimeError):
    pass


class ClassificationService:
    def __init__(
        self,
        checkpoint_path: str | None,
        threshold: float = 0.5,
        top_k: int = 5,
        mapping_path: str | None = None,
    ) -> None:
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else None
        self.threshold = threshold
        self.top_k = top_k
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model: torch.nn.Module | None = None
        self.category_labels: list[str] = []
        self.category_scope: dict[str, Any] | None = None
        self.attribute_labels: list[str] = []
        self.model_version = "unknown"
        self.image_size = 224
        self.mapping_path = mapping_path
        self.mapping = DEFAULT_MAPPING.copy()
        self.checkpoint_status = "unconfigured" if self.checkpoint_path is None else "unavailable"
        self.label_mappings_status = "unverified"
        self.unmapped_tag_fields = list(TAG_MAPPING_FIELDS)
        self._load_error: str | None = (
            "Classification checkpoint is not configured"
            if self.checkpoint_path is None
            else None
        )
        self._mapping_error: str | None = None

    def load(self) -> bool:
        self.model = None
        self._load_mapping()
        if self.checkpoint_path is None:
            self.checkpoint_status = "unconfigured"
            self._load_error = "Classification checkpoint is not configured"
            return False
        if not self.checkpoint_path.is_file():
            self.checkpoint_status = "unavailable"
            self._load_error = "Classification checkpoint is unavailable"
            return False

        try:
            checkpoint = torch.load(
                self.checkpoint_path,
                map_location=self.device,
                weights_only=True,
            )
            self.category_labels = checkpoint["category_labels"]
            self.attribute_labels = checkpoint["attribute_labels"]
            if (
                not isinstance(self.category_labels, list)
                or not self.category_labels
                or not all(isinstance(label, str) and label for label in self.category_labels)
                or not isinstance(self.attribute_labels, list)
                or not self.attribute_labels
                or not all(isinstance(label, str) and label for label in self.attribute_labels)
            ):
                raise ValueError("Checkpoint label metadata is invalid")
            self.category_scope = checkpoint.get("category_scope")
            if self.category_scope is not None and [
                item["name"] for item in self.category_scope["supported_categories"]
            ] != self.category_labels:
                raise ValueError("Checkpoint category labels do not match its training scope")
            self._validate_loaded_mapping()
            self.model_version = checkpoint.get("model_version", "1.0.0")
            preprocessing = checkpoint.get("preprocessing", {})
            self.image_size = int(preprocessing.get("image_size", 224))
            self.model = build_multitask_model(
                checkpoint.get("architecture", "mobilenet_v2"),
                category_count=len(self.category_labels),
                attribute_count=len(self.attribute_labels),
                pretrained=False,
            ).to(self.device)
            self.model.load_state_dict(checkpoint["model_state_dict"])
            self.model.eval()
            self.checkpoint_status = "loaded"
            self._load_error = None
            return True
        except (
            KeyError,
            RuntimeError,
            OSError,
            EOFError,
            pickle.UnpicklingError,
            TypeError,
            ValueError,
        ) as exc:
            self.model = None
            self.checkpoint_status = "unavailable"
            self._load_error = f"Could not load classification checkpoint: {exc.__class__.__name__}"
            return False

    def _load_mapping(self) -> None:
        self.mapping = DEFAULT_MAPPING.copy()
        self.label_mappings_status = "unavailable"
        self.unmapped_tag_fields = list(TAG_MAPPING_FIELDS)
        self._mapping_error = "Label mappings are unavailable"
        try:
            self.mapping = load_mapping(self.mapping_path)
        except LabelMappingUnavailableError:
            return
        self.label_mappings_status = "unverified"
        self._mapping_error = None

    def _validate_loaded_mapping(self) -> None:
        if self._mapping_error:
            return
        try:
            validate_mapping_labels(
                self.mapping,
                self.category_labels,
                self.attribute_labels,
            )
        except LabelMappingUnavailableError:
            self.mapping = DEFAULT_MAPPING.copy()
            self.label_mappings_status = "unavailable"
            self.unmapped_tag_fields = list(TAG_MAPPING_FIELDS)
            self._mapping_error = "Label mappings do not match the checkpoint labels"
            return

        self.unmapped_tag_fields = [
            field for field in TAG_MAPPING_FIELDS if not self.mapping[field]
        ]
        if set(self.category_labels) - set(self.mapping["category"]):
            if "category" not in self.unmapped_tag_fields:
                self.unmapped_tag_fields.append("category")
        self.label_mappings_status = (
            "partial" if self.unmapped_tag_fields else "available"
        )

    @property
    def unavailable_message(self) -> str:
        if self.checkpoint_status == "unconfigured":
            return "Classification checkpoint is not configured"
        return "Configured classification checkpoint is unavailable"

    @property
    def label_mapping_message(self) -> str | None:
        return self._mapping_error

    def predict(
        self,
        image_bytes: bytes,
        include_all_attributes: bool = False,
    ) -> dict[str, Any]:
        if self.model is None:
            raise CheckpointUnavailableError(
                self._load_error or "Classification checkpoint is unavailable"
            )

        try:
            image = Image.open(BytesIO(image_bytes)).convert("RGB")
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValueError("The uploaded file is not a valid image") from exc

        from torchvision import transforms

        transform = transforms.Compose(
            [
                transforms.Resize((self.image_size, self.image_size)),
                transforms.ToTensor(),
                transforms.Normalize(
                    mean=[0.485, 0.456, 0.406],
                    std=[0.229, 0.224, 0.225],
                ),
            ]
        )

        tensor = transform(image).unsqueeze(0).to(self.device)
        with torch.inference_mode():
            category_logits, attribute_logits = self.model(tensor)
            category_probs = torch.softmax(category_logits, dim=1).squeeze(0)
            attribute_probs = torch.sigmoid(attribute_logits).squeeze(0)

        top_categories = category_probs.topk(
            min(self.top_k, len(self.category_labels))
        ).indices.tolist()
        attribute_order = attribute_probs.argsort(descending=True).tolist()
        categories = [
            {
                "label": (
                    category_for_model_index(self.category_scope, index)["name"]
                    if self.category_scope is not None
                    else self.category_labels[index]
                ),
                "confidence": float(category_probs[index].item()),
            }
            for index in top_categories
        ]

        attributes = [
            {
                "label": self.attribute_labels[index],
                "confidence": float(attribute_probs[index].item()),
            }
            for index in attribute_order
            if float(attribute_probs[index].item()) >= self.threshold
        ]

        tags, mapping_warnings = apply_mapping(
            categories[0]["label"] if categories else "unknown",
            attributes,
            self.mapping,
        )
        warnings = list(mapping_warnings)
        if self._mapping_error:
            warnings.append(self._mapping_error)
        if not categories:
            warnings.append("No category labels are available")
        elif categories[0]["confidence"] < self.threshold:
            warnings.append("Predicted category is below the configured confidence threshold")
        if not attributes:
            warnings.append("No attribute predictions met the confidence threshold")

        result = {
            "model_version": self.model_version,
            "category": categories[0] if categories else {"label": "unknown", "confidence": 0.0},
            "top_categories": categories,
            "attributes": attributes,
            "trendvastra_tags": tags,
            "warnings": warnings,
        }
        if include_all_attributes:
            result["all_attributes"] = [
                {
                    "label": self.attribute_labels[index],
                    "confidence": float(attribute_probs[index].item()),
                }
                for index in attribute_order
            ]
        return result
