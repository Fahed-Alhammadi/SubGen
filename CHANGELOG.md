# Changelog

What changed in each version of SubGen (the container image `ghcr.io/fahed-alhammadi/subgen`), newest first.
Read it before you update:

```sh
docker compose pull && docker compose up -d
```

Sections marked **Before you update** need an action from you. Each version also has a
[release page](https://github.com/Fahed-Alhammadi/SubGen/releases) with the full notes.

## Unreleased

## 0.9.12 (2026-12-30)

**Security fix for the sign-in page.** No change in subtitles, settings or the files you edit. Updating is recommended.

**Sign-in link that led to another site.** A specially made link to your SubGen's sign-in page could send you on to another
website after you signed in. Someone had to get you to open that link first. The page now returns only to SubGen's own
pages. Versions 0.5.0 to 0.9.11 are affected.

**Safer releases.** SubGen's code is now scanned for security mistakes every week with CodeQL, which found this one. Before a
new image gets its version number, it is started on the data of the version before and makes a real subtitle.

**Other updates.** FastAPI 0.170.8 and huggingface-hub 2.9.0. CTranslate2, the engine that runs Whisper, stays at 4.9.4, the
version in 0.9.11.

## 0.9.11 (2026-12-23)

**Dependency updates and new guides.** No change in subtitles, settings or the files you edit.

**Sturdier model downloads.** huggingface-hub 2.8.0 picks up a model download where it stopped when the connection
breaks, instead of failing.

**Stricter form parsing.** python-multipart 0.0.37 rejects malformed form data more strictly and handles hostile input
faster. SubGen uses it for sign-in and for restoring a backup.

**Other updates.** FastAPI 0.168.3, uvicorn 0.58.0 and transformers 5.27.1.

**Documentation.** The README is short again and the details moved to guides in [docs/](docs/README.md): installing,
everyday use, models and translation, settings, and how it works. New on GitHub: a contributing guide, a support
page with the usual problems, a code of conduct, and forms for bug reports and suggestions. Nothing changes in the
app. All screenshots on GitHub and the website are new, from 0.9.10.

## 0.9.10 (2026-12-21)

**Optional allowed host names, and HSTS advice.** No change in subtitles, settings or the files you edit.

**Allowed host names.** The new optional `SUBGEN_ALLOWED_HOSTS` lists the names you open SubGen by, for example
`subgen.example.com` or `192.168.1.20`. SubGen then answers 400 to requests for any other name, which blocks
DNS-rebinding tricks, where a web page you visit points a name it controls at your server. Unset, which is the
default, nothing changes. `localhost` always works, so the container's health check keeps working.

**HSTS.** The README's reverse proxy section now shows how to turn on HSTS at the proxy, so browsers always use
HTTPS for SubGen's address.

**Lighter status polling.** The worker readout in the sidebar now asks a small `/api/status` endpoint every 10
seconds, instead of loading the whole Overview each time.

**Code checks.** Linting moved to ruff 0.17.8, and Dependabot keeps it current from now on.

## 0.9.9 (2026-12-21)

**PyTorch 2.16 on CUDA 13, with CUDA 12 kept for transcription.** No change in subtitles, settings or the files
you edit.

**Before you update:** for translation on the GPU, the host needs NVIDIA driver 580 or newer (`nvidia-smi` shows
the version). With an older driver nothing breaks: transcription still runs on the GPU and translation runs on
the CPU, and the log says so.

**Before you update (OPUS-MT):** if you translate with an OPUS-MT model (`Helsinki-NLP/opus-mt-*`), the server needs
internet access the first time a job uses it after the update (see below).

**Two CUDA versions in one image.** PyTorch, which runs local translation, moves from 2.10 to 2.16, which is
built for CUDA 13. faster-whisper (CTranslate2) is still built for CUDA 12, so the image now carries the CUDA 12
cuBLAS and cuDNN libraries for it as well.

**Security.** PyTorch 2.16 fixes the two PyTorch advisories the security check had been set to ignore
(PYSEC-2025-194 in TorchScript and PYSEC-2026-139 in the `torch.export` loader). SubGen used neither, and the check
now runs with no exceptions.

**OPUS-MT models move to safetensors.** PyTorch 2.16 no longer loads weight files in its old pre-2019 format,
because it can't read them safely, and every OPUS-MT model ships only that format. SubGen now downloads the
safetensors copy that Hugging Face's conversion bot published on the model, after checking it was made from the
same weights. An OPUS-MT model you already have gets it the first time a job uses it, and the old file is
removed. A model that only has the old format and no such copy can't be installed any more; NLLB-200 and M2M100
are not affected.

## 0.9.8 (2026-12-21)

**An About page.** No change in subtitles, settings or the files you edit.

**About SubGen.** A new About page at the end of the Settings menu shows the version (click it to copy), links to
help, feedback, the website, the source code and the release notes for your version, and the privacy policy. It
also holds SubGen's own license and the licenses of the fonts and Python packages in the image, readable without
an internet connection.

## 0.9.7 (2026-12-21)

**Stricter secret files and the test suite in the repository.** No change in subtitles, settings or the files you
edit.

**Before you update:** if a `SUBGEN_*_FILE` you use points to an empty file, SubGen now stops at start with an
error. Fill the file or remove the variable.

**The test suite is now in the repository.**

- The 526 pytest tests in `tests/` were kept out of git until now. Anyone building from source can run them with `pytest`.
- The tests make a fresh secret key on each run instead of a fixed one in the code.
- CI runs the whole suite on every push and pull request, including the audio tests.

**Secrets from files are checked more strictly.**

- An empty `SUBGEN_*_FILE` is refused at start with a clear error, instead of being read as an empty value.
- A secret file that root cannot read in the hardened container (no capabilities left) is read again as
  `PUID:PGID`, so a secret owned by that user works too.
- The release workflow now starts the image from a root-only secret file and signs in with it, and checks that a
  variable set together with its `_FILE` form, a missing file and an empty file are each refused.

## 0.9.6 (2026-12-09)

**Ubuntu 26.04 and Python 3.14.** The image now uses Ubuntu 26.04 LTS (Python 3.14, ffmpeg 8.0) instead of
24.04 (Python 3.12, ffmpeg 7). Same image size, no change in behaviour or settings.

**Dependency updates.** FastAPI 0.165.1, Uvicorn 0.55.0, pydantic-settings 2.16.4, Transformers 5.26.0.

## 0.9.5 (2026-12-04)

**Docker secrets.** `SUBGEN_ADMIN_PASSWORD_FILE`, `SUBGEN_ADMIN_USERNAME_FILE`, `SUBGEN_SECRET_KEY_FILE` and
`SUBGEN_TOTP_SECRET_FILE` read the value from a file such as `/run/secrets/…`. The container reads the file
before switching to `PUID`, so a root-only secret works. Setting a variable and its `_FILE` together is refused.
If you load a secret into the environment with your own `entrypoint:` override, you can drop it.

## 0.9.4 (2026-12-03)

**Smaller image.** The image no longer starts from NVIDIA's CUDA base image. PyTorch already ships the CUDA 12.8
libraries Whisper needs (cuBLAS, cuDNN 9), so they were in the image twice. This saves about 4.4 GB on disk.
No change in behaviour.

- The host still needs the NVIDIA driver and the NVIDIA Container Toolkit for GPU use, as before; `gpus: all` in
  `docker-compose.yaml` stays the same.
- After updating, you can free the space of the old image with `docker image prune` (removes unused images only).

## 0.9.3 (2026-12-01)

Maintenance release: no change in behaviour. Updates the libraries that download and run local models:
Transformers 5.23.0 → 5.24.1 and Hugging Face Hub 2.4.0 → 2.5.0.

## 0.9.2 (2026-11-29)

Maintenance release: no change in behaviour. FastAPI 0.163.2 → 0.165.0.

## 0.9.1 (2026-11-20)

**Security updates.** Updated libraries fix 15 security advisories. No change in behaviour.

- python-multipart 0.0.34 (uploads): several denial-of-service and parsing issues.
- Transformers 5.23 and Hugging Face Hub 2.4 (local translation, model downloads): code-execution and file-write
  issues when loading models.
- torch 2.10: code execution through untrusted checkpoint files. It stays on a CUDA 12 build, so the same NVIDIA
  drivers keep working.
- FastAPI, Uvicorn, SQLAlchemy and other libraries updated.

## 0.9.0 (2026-11-16)

**Quiet dialogue is no longer skipped, and subtitles are in sync.**

- Surround audio is mixed with the centre (dialogue) channel first, quiet speech is boosted before transcription, and
  speech detection is more sensitive (threshold 0.35 instead of 0.5). Whispers and quiet lines under music were
  missed before.
- When a file's audio starts after the video, the delay is now kept. Before, every subtitle was early by it.
- Words no longer jump to a line up to several seconds away; lines start where the voice starts (moved by at most
  0.8 s).
- On a GPU, a hallucination inside a 30-second piece removes only that sentence, not the whole piece.
- New settings in **Settings → Transcription**: speech detection threshold, boost quiet speech, focus on the
  dialogue channel.

Existing subtitles are not redone automatically: regenerate a movie's subtitles to get the improvements. Cached
transcripts from older versions are not reused, so Whisper runs again.

## 0.8.0 (2026-11-14)

**A simpler setup.** `docker-compose.yaml` and a four-line `.env` are all you edit; only the admin password is
required.

- `PUID`/`PGID` work from `.env`: the container gives `config/` and `models/` to that user, then runs SubGen as it
  with no Linux capabilities. Media folders are never touched.
- `SUBGEN_SECRET_KEY` is optional: a key is generated on first start in `config/secret_key`.
- Sign-in works over plain HTTP on a LAN; cookies become HTTPS-only automatically behind HTTPS.
  `SUBGEN_SECURE_COOKIES` is no longer needed.
- `SUBGEN_TRUSTED_PROXIES` accepts ranges, for example `172.18.0.0/16`.
- Device, compute type, file stability wait, upload size, free disk space, log detail, session length and login
  limits moved to **Settings** and apply without a restart.

**Before you update:** nothing is required; old compose and `.env` files keep working. To move to the short files,
see *Upgrading from 0.7 or earlier* in the [install guide](docs/guides/install.md#upgrading-from-07-or-earlier). If SubGen ran as root before, subtitles it wrote stay
owned by root; the guide has a command to fix them.

## 0.7.0 (2026-11-13)

**A redesigned interface.** Overview shows the file being subtitled on a media timeline with the pipeline steps;
Queue, Models and Libraries are comparison tables; Settings has a section menu; the editor's tools are tabs. New
bundled typefaces (Atkinson Hyperlegible Next and Mono). No API or configuration changes. Reload the browser tab
after updating.

## 0.6.0 (2026-11-13)

- **MIT License** (was Elastic License 2.0).
- **Models unload when idle** (Settings → Transcription, default 15 minutes), freeing GPU memory.
- **Disk space guard:** uploads and model downloads always leave `SUBGEN_MIN_FREE_MB` free (default 1 GB).
- API: `GET /api/uploads/space` and HTTP 507 when disk space runs low.

## 0.5.0 (2026-11-13)

- Clean URLs (`/queue`, `/editor/12`) instead of `#/…`; old bookmarks are upgraded.
- Two-factor sign-in from **Settings → Security**.
- Default models (Whisper Small, NLLB-200 600M) install themselves; switching models offers to delete the old one.
- Right-to-left subtitles start each line with a right-to-left marker, so punctuation stays on the correct side.

**Before you update:** the first start downloads about 3 GB of models. Offline servers: set
`SUBGEN_AUTO_INSTALL_MODELS=false` and copy models in. `SUBGEN_WHISPER_MODEL` and `SUBGEN_TRANSLATION_MODEL` are no
longer read; choose models on the **Models** page.

## 0.4.0 (2026-11-13)

A full rebuild of the subtitle pipeline, API and web interface: cached transcripts reused for every language, a new
subtitle-quality engine (re-segmentation, line wrapping, hallucination filtering), sentence-based translation,
requests rejected before their bodies are read when signed out or too large, a strict Content Security Policy, and a
new web interface without a build step.

## 0.3.1 (2026-11-13)

- Fix the smoke test for the published container image.

## 0.3.0 (2026-11-13)

- Pre-1.0 control and security features completed; better deployment and first-run documentation.

## 0.2.0 (2026-11-13)

- Install, select and test models and translation providers from the web interface.
- The machine-learning runtime loads only when a job runs.

## 0.1.2 (2026-11-13)

- Licensed under the Elastic License 2.0; documentation for the container release.

## 0.1.1 (2026-11-13)

- License and documentation updates.

## 0.1.0 (2026-11-13)

First public release: a self-hosted subtitle generator for media libraries, using faster-whisper for transcription
and local models for translation.
