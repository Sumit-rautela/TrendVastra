import argparse
import logging
from pathlib import Path

from app.services.visual_search import rebuild_index


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a FAISS index from the exported MySQL catalogue")
    parser.add_argument("--manifest", type=Path, default=Path("artifacts/visual-search/catalogue.json"))
    parser.add_argument("--index-dir", type=Path, default=Path("artifacts/visual-search"))
    parser.add_argument("--backend-url", default="http://127.0.0.1:5000")
    parser.add_argument("--batch-size", type=int, default=8, choices=range(1, 33))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    indexed, skipped = rebuild_index(args.manifest, args.index_dir, args.backend_url, args.batch_size)
    print(f"Indexed {indexed} products; skipped {skipped}")


if __name__ == "__main__":
    main()
