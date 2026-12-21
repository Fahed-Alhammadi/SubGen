"""Build check: the CUDA libraries faster-whisper (CTranslate2, CUDA 12) and torch (CUDA 13) need are in place.

cuDNN's CUDA 12 and CUDA 13 wheels install into the same folder (nvidia/cudnn/lib). The Dockerfile installs the
CUDA 12 build last on purpose: CTranslate2 runs Whisper's convolution layers through cuDNN, while the translation
models torch runs never call it. This fails the build if the files on disk are not the CUDA 12 build.
"""

import base64
import csv
import hashlib
import sys
from importlib import metadata
from pathlib import Path


def on_disk(distribution: str) -> tuple[int, int]:
    """(files matching the wheel, files changed since) for the distribution's shared libraries."""
    dist = metadata.distribution(distribution)
    matching = changed = 0
    for path, digest, _size in csv.reader((dist.read_text("RECORD") or "").splitlines()):
        if ".so" not in path:
            continue
        data = Path(dist.locate_file(path)).read_bytes()
        actual = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        if digest == f"sha256={actual}":
            matching += 1
        else:
            changed += 1
    return matching, changed


def main() -> int:
    nvidia = Path(metadata.distribution("torch").locate_file("nvidia"))
    needed = [
        nvidia / "cublas/lib/libcublas.so.12",  # CUDA 12 cuBLAS for CTranslate2
        nvidia / "cudnn/lib/libcudnn.so.9",  # cuDNN (CUDA 12 build, checked below)
        nvidia / "cu13/lib/libcublas.so.13",  # CUDA 13 cuBLAS for torch
    ]
    missing = [str(path) for path in needed if not path.exists()]
    if missing:
        print("Missing CUDA libraries:", *missing, sep="\n  ", file=sys.stderr)
        return 1
    matching, changed = on_disk("nvidia-cudnn-cu12")
    if not matching or changed:
        print(f"cuDNN on disk is not the CUDA 12 build ({matching} files match, {changed} differ)", file=sys.stderr)
        return 1
    print(f"CUDA libraries OK: CUDA 12 cuBLAS and cuDNN ({matching} files), CUDA 13 cuBLAS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
