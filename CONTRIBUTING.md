# Contributing to SubGen

Thank you for wanting to help. You do not have to write code for that: a clear bug report, a subtitle that came out
wrong, or a word that confused you is just as useful.

| You want to | Do this |
| --- | --- |
| report a bug | [Open a bug report](https://github.com/Fahed-Alhammadi/SubGen/issues/new?template=bug_report.yml) |
| suggest something | [Open a suggestion](https://github.com/Fahed-Alhammadi/SubGen/issues/new?template=feature_request.yml) |
| report a security problem | [Report it privately](https://github.com/Fahed-Alhammadi/SubGen/security/advisories/new), never in an issue |
| fix a text or a guide | Send a pull request right away |
| change how SubGen works | Open an issue first, so that we agree on the way before you spend an evening on it |

## Set up

You need Python 3.12 or newer (the image and CI use 3.14), [uv](https://docs.astral.sh/uv/), and `ffmpeg` and
`ffprobe` on your `PATH`. The install pulls in PyTorch, which is large; on Linux, the CPU-only wheel from the
PyTorch index is much smaller and is what CI uses.

```bash
git clone https://github.com/Fahed-Alhammadi/SubGen.git && cd SubGen
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
export SUBGEN_ADMIN_PASSWORD=dev-password-123 SUBGEN_SECURE_COOKIES=false SUBGEN_CONFIG_DIR=./data/config \
       SUBGEN_MODEL_DIR=./data/models SUBGEN_MEDIA_ROOT=./media
.venv/bin/uvicorn subgen.main:app --reload --port 8080
```

Open `http://localhost:8080`. The web interface has no build step: edit `subgen/static/` and reload.

To build the image yourself: `docker build -t subgen:local .` It is `linux/amd64` only.

## Check your change

CI runs these on every push and pull request that changes more than texts and pictures. Run them first:

```bash
.venv/bin/ruff check .
.venv/bin/python -m pytest -q
```

If you changed the container: `shellcheck docker/entrypoint.sh`, `docker build --check .`, and
`cp .env.example .env && docker compose config --quiet`.

Every pull request ends with one check, `CI passed`. It must be green before a merge.

CI has no GPU. If your change touches the NVIDIA path, say in the pull request whether you could try it on a GPU.

## What a good pull request looks like

- **One thing at a time.** Two small pull requests are easier than one big one.
- **A test that fails without your change**, if the project has tests for that part (it usually does: `tests/`).
- **Say how you tried it**, not only that the tests pass. For subtitle quality, which file and what was wrong.
- **A line in [CHANGELOG.md](CHANGELOG.md)** under "Unreleased" when users notice the change.
- **Keep [docs/API.md](docs/API.md) in step** when an endpoint changes.
- **No secrets**, real addresses, media files, model files or names of real people in code, tests or pictures.

## How SubGen is made

- **One process, one worker.** Jobs run strictly one at a time in a single worker thread, in priority order. That
  keeps one model in memory at a time and keeps the queue simple. `claim_next` is not safe across processes, so
  SubGen runs with one Uvicorn worker and one container per `/config`.
- **Transcribe once.** Whisper output is cached under a key made of the model, the settings that change the result,
  and the file's size and time. A second language or format reuses it.
- **Translate sentences, not cues.** Translation runs on sentence-sized units (up to 160 characters, never across a
  Whisper segment) and is spread back over the original cue times. Whole segments made OPUS-MT drop content.
- **Settings live in the database.** A schema in `settings_store.py` drives both validation and the Settings page.
  Environment variables are only for what is needed before the app starts: identity, the admin account, proxies.
- **A strict browser.** The interface is plain ES modules with a strict Content-Security-Policy: no inline scripts,
  no inline styles, no `style=` attributes. All colours live in `subgen/static/css/tokens.css`.

## Where things are

```text
subgen/
├── main.py            App assembly, security headers, background loops
├── guard.py           401 for signed-out /api calls and body-size limits, before FastAPI reads a body
├── config.py          Environment variables, _FILE secrets, generated session key
├── api/               HTTP routers (auth, jobs, libraries, media, models, settings, subtitles, system)
├── pipeline.py        Probe → audio → Whisper (cached) → segment → translate
├── segmentation.py    Subtitle-quality engine (re-segmentation, wrapping, hallucination filter)
├── worker.py          Job queue worker
├── media.py           Library scanning, Studio workspace
├── providers.py       Translation providers (Hugging Face, Ollama, LibreTranslate)
├── models.py          Model vault
├── settings_store.py  Settings schema and validation
├── languages.py       Language codes, names, NLLB/Whisper mappings
├── audio.py           ffprobe / ffmpeg
├── subtitles.py       Sidecar reading, writing and detection
├── db.py              SQLAlchemy models and migrations
└── static/            Web interface (no build step, native ES modules)
docker/entrypoint.sh   Container start: hand /config and /models to PUID/PGID, drop root
tests/                 pytest suite
docs/                  Guides, API reference, README pictures (docs/assets)
scripts/               screenshots.mjs (app screenshots), readme-pictures.mjs (docs/assets), and check-update.sh
                       (a release starts on the data of the version before)
Website/               Project website (GitHub Pages)
```

**Tech stack.** Server: Python, FastAPI, Uvicorn, SQLAlchemy with SQLite, Argon2 password hashing. Speech:
faster-whisper (CTranslate2), Silero voice detection, ffmpeg and ffprobe. Translation: Hugging Face Transformers
with PyTorch (NLLB-200, M2M100, Marian/OPUS-MT), or Ollama and LibreTranslate over HTTP. Image: Ubuntu 26.04,
`linux/amd64`, with CUDA 13 libraries from the PyTorch wheels for translation and CUDA 12 cuBLAS and cuDNN for
faster-whisper.

## Screenshots and README pictures

The screenshots come from a real SubGen with sample films, never a real library:

1. Make a few short films with spoken English and French (any text-to-speech voice) as MP4 with VP9 video and
   Opus audio. Chromium, which takes the screenshots, does not play H.264. Put them in `media/movies/` and
   `media/series/<show>/`, and one more file for Studio in `upload/`.
2. Start the released image with those folders mounted (`/media`, and the Studio file at `/demo/upload`), a
   throwaway password and `SUBGEN_SECURE_COOKIES=false`, published on `127.0.0.1:18080`.
3. In the Playwright image (`mcr.microsoft.com/playwright`, host network, `playwright-core` installed in it):
   `node scripts/screenshots.mjs setup`, then `node scripts/screenshots.mjs shots`. The first adds the libraries,
   scans, uploads and waits for the jobs; the second takes every page in dark, light and phone widths, and
   copies the website's set into `Website/assets/screenshots/`.
4. `node scripts/readme-pictures.mjs` makes `docs/assets/` from the new screenshots (the command is at the top of
   the script).

Remove the test container with its volumes afterwards.

## License

What you contribute is released under the [MIT License](LICENSE), like the rest of SubGen.
