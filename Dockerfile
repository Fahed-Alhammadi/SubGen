# One image supports both CPU and NVIDIA execution.
# Plain Ubuntu base: PyTorch's pip wheels already bring CUDA 12.8 cuBLAS and cuDNN 9, which
# CTranslate2 (faster-whisper) reuses through LD_LIBRARY_PATH. The nvidia/cuda base image added a
# second copy of the same libraries (~4.4 GB). The host only needs the NVIDIA driver + container toolkit.
FROM ubuntu:26.04 AS runtime
ARG TARGETARCH
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# Writable home and Hugging Face cache for the unprivileged user (PUID) inside the mounted volumes.
ENV HOME=/config HF_HOME=/models/huggingface
# What the nvidia/cuda base used to set: expose the GPU and its compute libraries to the container.
ENV NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=compute,utility
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.12/dist-packages/nvidia/cublas/lib:/usr/local/lib/python3.12/dist-packages/nvidia/cudnn/lib
RUN apt-get update && apt-get install -y --no-install-recommends python3.12 python3-pip ffmpeg curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY subgen ./subgen
RUN python3 -m pip install --break-system-packages . \
    && test -e /usr/local/lib/python3.12/dist-packages/nvidia/cublas/lib/libcublas.so.12 \
    && test -e /usr/local/lib/python3.12/dist-packages/nvidia/cudnn/lib/libcudnn.so.9
COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/subgen-entrypoint
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8080/health || exit 1
# Starts as root only to hand /config and /models to PUID:PGID, then runs SubGen as that user.
ENTRYPOINT ["/usr/local/bin/subgen-entrypoint"]
CMD ["python3", "-m", "uvicorn", "subgen.main:app", "--host", "0.0.0.0", "--port", "8080"]
