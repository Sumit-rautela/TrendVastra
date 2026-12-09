from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

import torch
from PIL import Image
from torch.utils.data import Dataset


RECORDS_MARKER = re.compile(r',\s*"records"\s*:\s*\[')


def _read_manifest(
    manifest_file: Path,
    max_records: int | None,
) -> tuple[dict, list[dict]]:
    if max_records is None:
        payload = json.loads(manifest_file.read_text(encoding="utf-8"))
        return payload, payload["records"]
    if max_records <= 0:
        raise ValueError("max_records must be a positive integer")

    decoder = json.JSONDecoder()
    with manifest_file.open("r", encoding="utf-8") as manifest:
        buffer = manifest.read(4096)
        match = RECORDS_MARKER.search(buffer)
        while match is None:
            more = manifest.read(4096)
            if not more:
                raise ValueError(f"Manifest has no records array: {manifest_file}")
            buffer += more
            match = RECORDS_MARKER.search(buffer)
        header = json.loads(buffer[: match.start()] + "}")
        buffer = buffer[match.end() :]
        position = 0
        records: list[dict] = []
        while len(records) < max_records:
            while position < len(buffer) and buffer[position].isspace():
                position += 1
            if position == len(buffer):
                buffer = manifest.read(1024 * 1024)
                position = 0
                if not buffer:
                    break
                continue
            if buffer[position] == "]":
                break
            try:
                record, end = decoder.raw_decode(buffer, position)
            except json.JSONDecodeError:
                more = manifest.read(1024 * 1024)
                if not more:
                    raise ValueError(f"Invalid record JSON in manifest: {manifest_file}")
                if position:
                    buffer = buffer[position:]
                    position = 0
                buffer += more
                continue
            if not isinstance(record, dict):
                raise ValueError(f"Manifest record must be an object: {manifest_file}")
            records.append(record)
            position = end
            while position < len(buffer) and buffer[position].isspace():
                position += 1
            if position < len(buffer) and buffer[position] == ",":
                position += 1
            elif position < len(buffer) and buffer[position] == "]":
                break
    header["records"] = records
    return header, records


class ManifestDataset(Dataset):
    def __init__(
        self,
        manifest_path: str,
        category_count: int,
        attribute_count: int,
        transform: Callable | None = None,
        use_bbox: bool = False,
        category_index_mapping: dict[int, int] | None = None,
        max_records: int | None = None,
    ) -> None:
        manifest_file = Path(manifest_path)
        if not manifest_file.is_file():
            raise FileNotFoundError(f"Dataset manifest not found: {manifest_file}")
        payload, self.records = _read_manifest(manifest_file, max_records)
        self.category_count = category_count
        self.attribute_count = attribute_count
        self.transform = transform
        self.use_bbox = use_bbox
        self.category_index_mapping = category_index_mapping
        self.dataset_root = Path(payload["dataset_root"])

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        record = self.records[index]
        image_path = Path(record["image_path"])
        if not image_path.is_absolute():
            image_path = self.dataset_root / image_path
        with Image.open(image_path) as image:
            image = image.convert("RGB")
            if self.use_bbox and record.get("bbox"):
                x1, y1, x2, y2 = record["bbox"]
                if x2 > x1 and y2 > y1:
                    image = image.crop((x1, y1, x2, y2))
        if self.transform is not None:
            image = self.transform(image)

        category_id = int(record["category"])
        if self.category_index_mapping is not None:
            if category_id not in self.category_index_mapping:
                raise ValueError(
                    f"Manifest category ID {category_id} is unsupported by the training scope"
                )
            category_id = self.category_index_mapping[category_id]
        if not 0 <= category_id < self.category_count:
            raise ValueError(
                f"Category target {category_id} is outside the configured model output range"
            )
        category = torch.tensor(category_id, dtype=torch.long)
        attribute_values = torch.tensor(record["attributes"], dtype=torch.float32)
        validity_mask = (attribute_values != 0).float()
        return image, category, (attribute_values, validity_mask)
