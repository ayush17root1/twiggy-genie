"""Safely download and extract the Twiggy Genie dataset archive."""

import argparse
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

DEFAULT_DATASET_URL = (
    "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
)


def safe_extract_zip(zip_path: Path, dest_dir: Path) -> list[str]:
    """Extract zip entries into dest_dir, rejecting any path-traversal or absolute paths."""
    base = dest_dir.resolve()
    base.mkdir(parents=True, exist_ok=True)
    extracted: list[str] = []

    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = info.filename
            # Reject drive-letter / absolute paths or parent-dir traversal.
            if name.startswith(("/", "\\")) or ":" in name.split("/")[0]:
                raise ValueError(f"Unsafe absolute path in archive: {name!r}")
            target = (base / name).resolve()
            if target != base and base not in target.parents:
                raise ValueError(f"Archive entry escapes target directory: {name!r}")
            # Reject symlinks inside zip archives.
            unix_mode = info.external_attr >> 16
            if unix_mode and (unix_mode & 0o170000) == 0o120000:
                raise ValueError(f"Refusing to extract symlink entry: {name!r}")

        zf.extractall(base)
        extracted = [info.filename for info in zf.infolist()]
    return extracted


def fetch_dataset(url: str = DEFAULT_DATASET_URL, data_root: Path = Path("data")) -> Path:
    """Download twiggy_genie_v1.zip into data_root and extract safely."""
    data_root.mkdir(parents=True, exist_ok=True)
    zip_path = data_root / "twiggy_genie_v1.zip"
    if not zip_path.exists():
        print(f"Downloading {url} -> {zip_path}")
        urllib.request.urlretrieve(url, zip_path)
    else:
        print(f"Using existing archive: {zip_path}")

    entries = safe_extract_zip(zip_path, data_root)
    print(f"Safely extracted {len(entries)} entries into {data_root.resolve()}")
    return data_root / "twiggy_genie_v1"


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch and safely extract the Twiggy dataset.")
    parser.add_argument("--url", default=os.getenv("DATASET_URL", DEFAULT_DATASET_URL))
    parser.add_argument("--dest", type=Path, default=Path("data"))
    args = parser.parse_args()
    dataset_dir = fetch_dataset(url=args.url, data_root=args.dest)
    print(f"Dataset ready at: {dataset_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
