<h1 align="center">
  <a href="https://fahed-alhammadi.github.io/SubGen/"><img src="docs/assets/header.png" alt="SubGen: hear, translate, write. A media timeline under the three steps, beside SubGen's live view of a film being transcribed." width="100%"></a>
</h1>

<p align="center">
  <b>Subtitles for your whole media library, made on your own server.</b><br>
  A self-hosted subtitle generator: local speech recognition and translation, in one Docker container.
</p>

<p align="center">
  <a href="https://github.com/Fahed-Alhammadi/SubGen/releases/latest"><img src="https://img.shields.io/github/v/release/Fahed-Alhammadi/SubGen?label=release&color=2563EB" alt="Latest release"></a>
  <a href="https://github.com/Fahed-Alhammadi/SubGen/actions/workflows/ci.yaml"><img src="https://github.com/Fahed-Alhammadi/SubGen/actions/workflows/ci.yaml/badge.svg?branch=main" alt="CI status"></a>
  <a href="https://github.com/Fahed-Alhammadi/SubGen/pkgs/container/subgen"><img src="https://img.shields.io/badge/image-ghcr.io-2563EB?logo=docker&logoColor=white" alt="Container image on GitHub Container Registry"></a>
  <img src="https://img.shields.io/badge/runs%20on-CPU%20%7C%20NVIDIA%20GPU-3F3F46" alt="Runs on CPU or NVIDIA GPU">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2563EB" alt="MIT License"></a>
</p>

<p align="center">
  <a href="#quick-start"><b>Quick start</b></a> ·
  <a href="https://fahed-alhammadi.github.io/SubGen/">Website</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="CHANGELOG.md">What's new</a> ·
  <a href="SUPPORT.md">Get help</a>
</p>

---

You have films and series on your own server, and many of them have no subtitles, or none in the language you
need. SubGen watches your media folders, listens to each file with
[faster-whisper](https://github.com/SYSTRAN/faster-whisper), translates with local models, and writes subtitle
files (`Movie (2024).ar.srt`) beside each video, where Plex, Jellyfin and Emby find them. Your media never
leaves your server.

> **Status:** active development before 1.0. Pin a versioned image, keep backups, and check results on a few
> files before you let it run over a library you can't replace.

## Contents

- [Why SubGen](#why-subgen) · [Quick start](#quick-start) · [Features](#features) · [How it works](#how-it-works)
- [Updating](#updating), [backup and restore](#backup-and-restore) · [Documentation](#documentation) · [Screenshots](#screenshots)
- [Development](#development) · [Security](#security), [support](#support), [contributing](#contributing) and [license](#license)

## Why SubGen

- **Your media stays home.** Speech recognition and translation run on your server. Nothing is sent to a cloud
  service.
- **Subtitles you can read.** Cues are cut at sentence ends and pauses, wrapped into balanced lines, and kept on
  screen long enough to read.
- **In sync, quiet lines included.** Whispered dialogue is boosted and cue starts follow the voice, even when the
  audio track starts late.
- **Hands off.** Point it at your libraries; new files get subtitles in the languages you chose, and languages
  that already have subtitles are skipped.
- **Two short files to run it.** A compose file and an `.env` with one password. It runs as your user, never root.

## Quick start

You need Linux with Docker Compose v2 on an `amd64` machine. An NVIDIA GPU is optional.

```bash
mkdir subgen && cd subgen
curl -fsSLO https://raw.githubusercontent.com/Fahed-Alhammadi/SubGen/main/docker-compose.yaml
curl -fsSL https://raw.githubusercontent.com/Fahed-Alhammadi/SubGen/main/.env.example -o .env
chmod 600 .env
```

1. In `.env`, set `SUBGEN_ADMIN_PASSWORD` (at least 12 characters), and `PUID`/`PGID` to the user that owns your
   media (`id -u` and `id -g`).
2. In `docker-compose.yaml`, replace `/path/to/movies` and `/path/to/tv` with your media folders. Remove
   `gpus: all` if the host has no NVIDIA GPU.
3. Start it, then open `http://YOUR_SERVER:8080` and sign in:

```bash
docker compose up -d
```

The default models (about 3 GB) download on first start. Try a short clip in **Studio**, then add your folders
under **Libraries** and select **Scan**.

> [!IMPORTANT]
> SubGen writes subtitles into your media folders, so `PUID`/`PGID` needs write access there. For access from
> outside your LAN, put it behind a reverse proxy with HTTPS: see the [install guide](docs/guides/install.md#reverse-proxy).

## Features

### Subtitles you can read, in sync

<img src="docs/assets/editor.png" alt="The subtitle editor: a video preview with a live caption on the left, and the cues with their start and end times on the right, one with a reading-speed warning." width="100%">

- Cues follow sentences and pauses, with your line length, line count and on-screen time.
- Surround audio is mixed towards the dialogue, and whispers are raised so they are not lost.
- Cue starts follow the voice, even when the audio track starts late.
- Lines Whisper invents during music or silence ("Thanks for watching") are removed.
- An editor with a video preview, timing tools and reading-speed warnings.

### Your whole library, hands off

<img src="docs/assets/library.png" alt="A Movies library with three films, each with English and Arabic subtitles already written." width="100%">

- Each library has its own languages and formats: SRT, ASS or WebVTT.
- Languages that already have subtitles are skipped, embedded tracks too if you want.
- The right audio track is picked in files with several languages.
- Files still being copied are left alone, and an unmounted share is never pruned.

### One file, right now

<img src="docs/assets/studio.png" alt="Studio: a drop area for a video or audio file, and one upload with finished German, Spanish, Arabic and English subtitles." width="100%">

- Drop any video or audio file in **Studio** and download its subtitles. No library needed.
- Uploads are deleted on their own after the time you set.

### Models on your own server

<img src="docs/assets/models.png" alt="The Models page: Whisper models from Tiny to Large v3 with their size, Whisper Small marked as in use." width="100%">

- Whisper from Tiny to Large v3; NLLB-200, M2M100 or OPUS-MT for translation, or your own Ollama or LibreTranslate.
- Transcribe once, translate many: other languages and formats skip Whisper.
- One image for CPU and NVIDIA GPUs; models are unloaded when idle to free GPU memory.

[**See the full list of features**](docs/features.md), and what SubGen [can't do yet](docs/features.md#known-limitations).

## How it works

```mermaid
flowchart LR
    media[("Your media<br>/media")] --> audio["<b>Audio</b><br>pick track, dialogue mix,<br>raise quiet speech"]
    audio --> whisper["<b>Whisper</b><br>speech to text<br>with word times"]
    whisper --> cues["<b>Cues</b><br>clean up, cut,<br>wrap lines"]
    cues --> translate["<b>Translate</b><br>local model, Ollama<br>or LibreTranslate"]
    translate --> file[["Movie.ar.srt<br>beside the video"]]
    cues --> file
```

SubGen is one container: a web interface and JSON API, a scheduler that scans your libraries, and one worker that
runs jobs one at a time. Jobs, settings and transcripts live in SQLite under `/config`, models under `/models`.
A transcript is cached, so a second language or format of the same file skips Whisper.

SubGen contacts Hugging Face only to search for and download models, and Ollama or LibreTranslate only if you
choose them and enter their address. It sends no usage data. More in [How it works](docs/guides/how-it-works.md).

## Updating

```bash
docker compose pull
docker compose up -d
```

Read the [changelog](CHANGELOG.md) first: it says when you need to act. Database changes run on their own at
start. Pin a version (`ghcr.io/fahed-alhammadi/subgen:0.9`) if you want to choose when to update.

## Backup and restore

**System → Backup** downloads a snapshot of the database: settings, libraries, jobs, transcripts and the audit log.
A restore is checked, then applied on restart. Media, subtitles and models are not in the backup.

## Documentation

| | |
| --- | --- |
| [Installing](docs/guides/install.md) | Requirements, both files, every environment variable, Docker secrets, reverse proxy, GPU, upgrading |
| [Everyday use](docs/guides/everyday-use.md) | Libraries, Studio, queue, editor, subtitle file names |
| [Models and translation](docs/guides/models-and-translation.md) | Which models to pick, where they are stored, Ollama and LibreTranslate |
| [Settings](docs/guides/settings.md) | Every setting and its default, two-factor sign-in |
| [How it works](docs/guides/how-it-works.md) | Each step from audio to subtitle, what SubGen contacts, how it is protected |
| [All features](docs/features.md) | The full list, and known limitations |
| [API reference](docs/API.md) | The HTTP API the web interface uses |

## Screenshots

<details>
<summary><b>Show more of SubGen</b></summary>

<br>

| Overview | Queue |
| --- | --- |
| ![The Overview: the film being transcribed on a media timeline, the next jobs and the last 24 hours](screenshots/web/dashboard.png) | ![The queue with filters, search and one action per job](screenshots/web/queue.png) |
| **Settings** | **About** |
| ![Settings with a section menu on the left and the transcription settings](screenshots/web/settings.png) | ![About SubGen with the version, help, project and legal links](screenshots/web/about.png) |
| **Light theme** | **On a phone** |
| ![The subtitle editor in the light theme](screenshots/web/light/editor.png) | <img src="screenshots/web/mobile/dashboard.png" alt="The Overview on a phone" width="260"> |

</details>

The pictures use sample films. Settings and About come from SubGen 0.9.8; the others from 0.7, so their sidebar still
shows that version. Those pages have not changed in a way you would see since then.

## Development

Python 3.14 with FastAPI and SQLite on the server, plain JavaScript modules in the browser (no build step).

```bash
uv venv --python 3.14 .venv && uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m pytest -q
```

[CONTRIBUTING.md](CONTRIBUTING.md) has the setup, the checks and a map of the code. SubGen stands on
[faster-whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2](https://github.com/OpenNMT/CTranslate2),
[Hugging Face Transformers](https://github.com/huggingface/transformers), [PyTorch](https://pytorch.org),
[Silero VAD](https://github.com/snakers4/silero-vad), [FFmpeg](https://ffmpeg.org) and
[FastAPI](https://fastapi.tiangolo.com). Thank you.

## Security

Found a weak spot? Please [report it privately](https://github.com/Fahed-Alhammadi/SubGen/security/advisories/new),
not in an issue. [SECURITY.md](SECURITY.md) says what happens then, and how to run SubGen safely.

## Support

Questions and problems go to [GitHub Issues](https://github.com/Fahed-Alhammadi/SubGen/issues).
[SUPPORT.md](SUPPORT.md) has the usual problems and what to try first, which often solves it.

## Contributing

Bug reports, ideas and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md), and please keep to
the [code of conduct](CODE_OF_CONDUCT.md).

## License

SubGen is free and open source under the [MIT License](LICENSE), and comes without warranty of any kind. The
libraries and the Atkinson Hyperlegible fonts it is built with keep their own licenses; **About SubGen** in the app
lists them all.

---

© 2026 Fahed Alhammadi. All rights reserved.
