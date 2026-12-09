from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
import warnings
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlsplit

import faiss
import httpx
import numpy as np
import open_clip
import torch
from huggingface_hub import hf_hub_download
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)
MODEL_NAME = "ViT-B-32"
PRETRAINED = "laion2b_s34b_b79k"
MODEL_REPOSITORY = "laion/CLIP-ViT-B-32-laion2B-s34B-b79K"
MODEL_REVISION = "1a25a446712ba5ee05982a381eed697ef9b435cf"
MODEL_VERSION = f"open_clip:{MODEL_NAME}:{PRETRAINED}:{MODEL_REVISION}"
DIMENSION = 512
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_CATALOGUE_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class VisualSearchUnavailable(RuntimeError):
    pass


def decode_image(contents: bytes, max_bytes: int = MAX_IMAGE_BYTES) -> Image.Image:
    if len(contents) > max_bytes:
        raise ValueError("Image exceeds the size limit")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(contents)) as image:
                if image.format not in ALLOWED_FORMATS:
                    raise ValueError("Unsupported image format")
                if image.width > 10_000 or image.height > 10_000 or image.width * image.height > MAX_IMAGE_PIXELS:
                    raise ValueError("Image dimensions exceed the limit")
                image.load()
                return ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("Invalid image data") from exc


def catalogue_image_url(source: str, backend_url: str) -> str:
    parsed = urlsplit(source)
    if not parsed.scheme and not parsed.netloc:
        decoded_path = unquote(parsed.path)
        if (
            not decoded_path.startswith(("/catalogue/", "/uploads/"))
            or "\\" in decoded_path
            or any(part in (".", "..") for part in decoded_path.split("/"))
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Unsupported catalogue image path")
        return backend_url.rstrip("/") + source
    if (
        parsed.scheme == "https"
        and parsed.hostname == "res.cloudinary.com"
        and not parsed.username
        and not parsed.password
        and parsed.port in (None, 443)
        and not parsed.fragment
    ):
        return source
    raise ValueError("Unsupported catalogue image origin")


class VisualSearchService:
    def __init__(self, index_dir: str | Path):
        self.index_dir = Path(index_dir)
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model = None
        self.preprocess = None
        self.index = None
        self.metadata = None
        self._index_version = None
        self._lock = threading.RLock()

    def load_model(self) -> None:
        with self._lock:
            if self.model is not None:
                return
            try:
                weights = hf_hub_download(
                    repo_id=MODEL_REPOSITORY,
                    filename="open_clip_model.safetensors",
                    revision=MODEL_REVISION,
                )
                config = open_clip.get_pretrained_cfg(MODEL_NAME, PRETRAINED)
                model, _, preprocess = open_clip.create_model_and_transforms(
                    MODEL_NAME,
                    pretrained=weights,
                    device=self.device,
                    image_mean=config["mean"],
                    image_std=config["std"],
                    image_interpolation=config["interpolation"],
                    image_resize_mode=config["resize_mode"],
                )
                self.model = model.eval()
                self.preprocess = preprocess
            except (OSError, RuntimeError, ValueError) as exc:
                logger.exception("CLIP model could not be loaded")
                raise VisualSearchUnavailable("Visual search model is unavailable") from exc

    def embed(self, images: list[Image.Image]) -> np.ndarray:
        self.load_model()
        with self._lock, torch.inference_mode():
            tensors = torch.stack([self.preprocess(image) for image in images]).to(self.device)
            vectors = self.model.encode_image(tensors).float()
            if not torch.isfinite(vectors).all() or (vectors.norm(dim=-1) == 0).any():
                raise VisualSearchUnavailable("Visual search produced invalid embeddings")
            vectors = torch.nn.functional.normalize(vectors, dim=-1)
            result = vectors.cpu().numpy().astype("float32")
        if result.shape != (len(images), DIMENSION) or not np.isfinite(result).all():
            raise VisualSearchUnavailable("Visual search produced invalid embeddings")
        return result

    def load_index(self) -> None:
        with self._lock:
            try:
                pointer = self.index_dir / "current.json"
                raw = pointer.read_bytes()
                version = hashlib.sha256(raw).hexdigest()
                if self.index is not None and version == self._index_version:
                    return
                metadata = json.loads(raw)
                index_name = metadata["index_file"]
                if Path(index_name).name != index_name or not index_name.endswith(".faiss"):
                    raise ValueError("Invalid index filename")
                index_path = self.index_dir / index_name
                if hashlib.sha256(index_path.read_bytes()).hexdigest() != metadata["sha256"]:
                    raise ValueError("Index checksum mismatch")
                index = faiss.read_index(str(index_path))
                products = metadata["products"]
                if (
                    metadata["model"] != MODEL_VERSION
                    or metadata["dimension"] != DIMENSION
                    or index.d != DIMENSION
                    or not isinstance(index, faiss.IndexFlatIP)
                    or not isinstance(products, list)
                    or not products
                    or index.ntotal != len(products)
                    or any(
                        not isinstance(item, dict)
                        or type(item.get("product_id")) is not int
                        or item["product_id"] <= 0
                        for item in products
                    )
                    or len({item["product_id"] for item in products}) != len(products)
                    or not isinstance(metadata.get("version"), str)
                    or not metadata["version"]
                ):
                    raise ValueError("Index metadata mismatch")
                self.index = index
                self.metadata = metadata
                self._index_version = version
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, json.JSONDecodeError) as exc:
                logger.warning("Visual search index unavailable or invalid: %s", type(exc).__name__)
                self.index = None
                self.metadata = None
                self._index_version = None
                raise VisualSearchUnavailable("Visual search index is unavailable; rebuild it") from exc

    def search(self, image: Image.Image, top_k: int, minimum_similarity: float) -> dict:
        with self._lock:
            self.load_index()
            vector = self.embed([image])
            scores, positions = self.index.search(vector, min(top_k, self.index.ntotal))
            results = []
            for score, position in zip(scores[0], positions[0]):
                if position >= 0 and float(score) >= minimum_similarity:
                    results.append({
                        "product_id": self.metadata["products"][int(position)]["product_id"],
                        "similarity": max(-1.0, min(1.0, float(score))),
                        "rank": len(results) + 1,
                    })
            return {"model_version": MODEL_VERSION, "index_version": self.metadata["version"], "results": results}


def rebuild_index(manifest: Path, index_dir: Path, backend_url: str, batch_size: int) -> tuple[int, int]:
    records = json.loads(manifest.read_text(encoding="utf-8"))["products"]
    if not isinstance(records, list) or not records:
        raise ValueError("Catalogue contains no products")
    service = VisualSearchService(index_dir)
    index = faiss.IndexFlatIP(DIMENSION)
    metadata = []
    skipped = 0
    batch_images = []
    batch_records = []
    seen = set()

    def flush() -> None:
        if batch_images:
            index.add(service.embed(batch_images))
            metadata.extend(batch_records)
            batch_images.clear()
            batch_records.clear()

    with httpx.Client(timeout=15, follow_redirects=False) as client:
        for record in records:
            product_id = record.get("product_id")
            source = record.get("image_url")
            try:
                if not isinstance(product_id, int) or isinstance(product_id, bool) or product_id <= 0 or product_id in seen:
                    raise ValueError("Invalid or duplicate product ID")
                seen.add(product_id)
                if not isinstance(source, str) or not source:
                    raise ValueError("Missing image")
                url = catalogue_image_url(source, backend_url)
                with client.stream("GET", url) as response:
                    response.raise_for_status()
                    contents = bytearray()
                    for chunk in response.iter_bytes():
                        contents.extend(chunk)
                        if len(contents) > MAX_CATALOGUE_IMAGE_BYTES:
                            raise ValueError("Image exceeds the size limit")
                image = decode_image(bytes(contents), MAX_CATALOGUE_IMAGE_BYTES)
                batch_images.append(image)
                batch_records.append({"product_id": product_id, "image_url": source})
            except ValueError as exc:
                skipped += 1
                logger.warning("Skipping product %s: %s", product_id, exc)
            except httpx.HTTPError as exc:
                skipped += 1
                logger.warning("Skipping product %s: image request failed (%s)", product_id, type(exc).__name__)
            if len(batch_images) >= batch_size:
                flush()
        flush()
    if not metadata:
        raise ValueError("No valid catalogue images; existing index was not replaced")
    index_dir.mkdir(parents=True, exist_ok=True)
    version = uuid.uuid4().hex
    index_name = f"index-{version}.faiss"
    index_path = index_dir / index_name
    faiss.write_index(index, str(index_path))
    payload = {
        "version": version,
        "model": MODEL_VERSION,
        "dimension": DIMENSION,
        "index_file": index_name,
        "sha256": hashlib.sha256(index_path.read_bytes()).hexdigest(),
        "products": metadata,
    }
    temporary = index_dir / f"current-{version}.tmp"
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    temporary.replace(index_dir / "current.json")
    return len(metadata), skipped
