# One image supports both CPU and NVIDIA execution.
# Plain Ubuntu base: the CUDA libraries come as pip wheels, so no nvidia/cuda base image is needed.
# Two CUDA versions side by side: torch (translation) brings CUDA 13, and the `cuda12` extra brings the
# CUDA 12 cuBLAS and cuDNN that CTranslate2 (faster-whisper) is built for, found through LD_LIBRARY_PATH
# (torch finds its own CUDA 13 libraries by itself).
# The host only needs the NVIDIA driver (580+ for CUDA 13; translation falls back to the CPU on older
# drivers) and the NVIDIA Container Toolkit.
FROM ubuntu:26.04 AS runtime
ARG TARGETARCH
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# Writable home and Hugging Face cache for the unprivileged user (PUID) inside the mounted volumes.
ENV HOME=/config HF_HOME=/models/huggingface
# What the nvidia/cuda base used to set: expose the GPU and its compute libraries to the container.
ENV NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=compute,utility
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.14/dist-packages/nvidia/cublas/lib:/usr/local/lib/python3.14/dist-packages/nvidia/cudnn/lib
RUN apt-get update && apt-get install -y --no-install-recommends python3.14 python3-pip ffmpeg curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY subgen ./subgen
COPY docker/check_cuda_libs.py /tmp/
# cuDNN's CUDA 12 and CUDA 13 builds share one folder; the second command puts the CUDA 12 build (the `cuda12`
# extra in pyproject.toml) there again, last, on purpose: Whisper uses cuDNN, the translation models do not.
RUN python3 -m pip install --break-system-packages ".[cuda12]" \
    && python3 -m pip install --break-system-packages --no-deps --force-reinstall \
       $(sed -n 's/^cuda12 = \[\(.*\)\]$/\1/p' pyproject.toml | tr -d '",') \
    && python3 -I /tmp/check_cuda_libs.py && rm /tmp/check_cuda_libs.py
COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/subgen-entrypoint
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8080/health || exit 1
# Starts as root only to hand /config and /models to PUID:PGID, then runs SubGen as that user.
ENTRYPOINT ["/usr/local/bin/subgen-entrypoint"]
CMD ["python3", "-m", "uvicorn", "subgen.main:app", "--host", "0.0.0.0", "--port", "8080"]
