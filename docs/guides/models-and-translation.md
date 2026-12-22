# Models and translation

Which speech and translation models SubGen can use, where they are stored, how they are loaded, and the three
ways to translate.

## Models

The **Models** page lists recommended models with one-click install:

| Model | Kind | Size | Notes |
| --- | --- | --- | --- |
| `Systran/faster-whisper-small` | Whisper | 0.5 GB | Balanced CPU default |
| `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | Whisper | 1.6 GB | Recommended on NVIDIA GPUs |
| `Systran/faster-whisper-large-v3` | Whisper | 3.1 GB | Best multilingual accuracy |
| `facebook/nllb-200-distilled-600M` | Translation | 2.5 GB | 200 languages, default |
| `facebook/m2m100_418M` | Translation | 1.9 GB | Lighter, 100 languages |
| `Helsinki-NLP/opus-mt-*` | Translation | 0.3 GB | Fast single-pair models |

Any CTranslate2 Whisper repository or Transformers seq2seq translation repository on Hugging Face can
be installed from the search box. Downloads skip unused framework weights (TensorFlow, Flax, ONNX) and
are stored in the `models` folder:

```text
models/
├── whisper/Systran/faster-whisper-small/
└── translation/facebook/nllb-200-distilled-600M/
```

## Installing and removing

The models in use are installed automatically when they are missing (on first start, Whisper Small and
NLLB-200 600M); the queue waits while they download. Any model that is not in use, including the
defaults, can be deleted. When you switch to another model, SubGen offers to delete the old one or keep it.

Set `SUBGEN_AUTO_INSTALL_MODELS=false` on servers without internet access and copy models into the folders
above instead.

## Memory

Jobs run one at a time, in priority order, so a long queue never runs several models at once. Loaded
models stay in memory between jobs and are released after 15 idle minutes (**Settings → Transcription →
Unload models when idle**; 0 keeps them loaded), which frees GPU memory for other containers. The next job
reloads them in a few seconds.

## Translation providers

- **Local Hugging Face:** NLLB-200, M2M100, and Marian/OPUS-MT models from `/models`. Uses the GPU
  when available. Some older models, every OPUS-MT model among them, only publish their weights in an old
  PyTorch file format that PyTorch no longer loads, because it can't read it safely. For those, SubGen
  downloads the safetensors copy that Hugging Face's conversion bot published on the model, and refuses
  a model that has none. An OPUS-MT model installed before 0.9.9 gets the copy the first time a job uses
  it, so the server needs internet access then.
- **Ollama:** any local LLM through `/api/chat` with validated JSON output and automatic batch
  splitting.
- **LibreTranslate:** a private LibreTranslate server, with batched requests.

Pick the provider in **Settings → Translation**. Each one has a connection test there.

When Ollama or LibreTranslate runs in another container, attach both to the same Docker network and
use the service name in the URL. When it runs directly on the host, use an address reachable from the
container, not `127.0.0.1`.
