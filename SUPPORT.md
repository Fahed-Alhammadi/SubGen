# Getting help

SubGen is made by one person. A question with the right details gets a good answer much sooner.

## Look here first

| What you see | Try this |
| --- | --- |
| The container stops at start with `set either … or …_FILE, not both`, `cannot read`, or `is empty` | A secret is set twice, or its file is missing or empty. Keep only one of the two, and check the file. See [Docker secrets](docs/guides/install.md#docker-secrets). |
| `cannot switch to PUID=… PGID=…` in `docker logs subgen` | The container lacks the `CHOWN`, `SETUID` and `SETGID` capabilities. Use the `cap_add` line from the [compose file](docker-compose.yaml). |
| `docker compose up` says `could not select device driver "" with capabilities: [[gpu]]` | The host has no NVIDIA GPU, or no NVIDIA Container Toolkit. Remove `gpus: all` from `docker-compose.yaml`. |
| Jobs wait and nothing starts right after the first start | The default models (about 3 GB) are still downloading. **Models** shows the progress. |
| A job fails with permission denied, or no subtitle appears beside the video | `PUID`/`PGID` can't write in that media folder. Give that user write access, or add the folder's group with `group_add`. |
| The folder picker says "SubGen cannot read this folder" | Same cause: the folder is not readable for `PUID`/`PGID`. |
| "Could not detect the spoken language" | Set the spoken language in **Settings → Transcription**, or on the job when you generate it. |
| Whispered or quiet lines are missing | Lower **Speech detection threshold** in **Settings → Transcription**, and keep **Boost quiet speech** on. A larger Whisper model helps too. |
| Subtitles are early or late | Use **Edit** and **Timing** to shift the whole file, and tell us about the file in an issue: timing bugs are worth fixing. |
| Translation runs on the CPU although transcription uses the GPU | The NVIDIA driver is older than 580. `nvidia-smi` shows the version; the log says so too. Update the driver. |
| An OPUS-MT model refuses to load | It needs a one-time download of its safetensors copy. Give the server internet access once, or choose NLLB-200. See [Models and translation](docs/guides/models-and-translation.md). |
| Behind a reverse proxy, everybody is blocked from signing in after a few wrong passwords | Set `SUBGEN_TRUSTED_PROXIES` to the proxy's address or Docker network range. See [Reverse proxy](docs/guides/install.md#reverse-proxy). |
| `400 Bad Request` for every page | `SUBGEN_ALLOWED_HOSTS` is set and does not list the name you used. Add it, or remove the variable. |

The [documentation](docs/README.md) has the rest.

## Ask

- **A question or a problem:** [open an issue](https://github.com/Fahed-Alhammadi/SubGen/issues/new/choose). Look through
  the [existing ones](https://github.com/Fahed-Alhammadi/SubGen/issues?q=is%3Aissue) first, also the closed ones. Say
  which version you run (**System** page, or `docker logs subgen | grep started`), CPU or GPU, and copy the error from
  the job's details in the **Queue**.
- **A security problem:** [report it privately](https://github.com/Fahed-Alhammadi/SubGen/security/advisories/new).

Please leave out passwords, tokens, personal data and your media files.

Only the [latest release](https://github.com/Fahed-Alhammadi/SubGen/releases/latest) is supported. If yours is older,
update first: the problem may be gone.
