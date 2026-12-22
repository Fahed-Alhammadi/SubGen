# Installing SubGen

Everything you need to run SubGen with Docker Compose: the two files, the first run, more libraries, every
environment variable, Docker secrets, a reverse proxy, the GPU, updates and backups.

- [Requirements](#requirements)
- [Install](#install)
- [First run](#first-run)
- [Multiple media libraries](#multiple-media-libraries)
- [Configuration](#configuration)
- [Docker secrets](#docker-secrets)
- [Reverse proxy](#reverse-proxy)
- [CPU and NVIDIA GPU](#cpu-and-nvidia-gpu)
- [Backup and restore](#backup-and-restore)
- [Updating](#updating)
- [Upgrading from 0.7 or earlier](#upgrading-from-07-or-earlier)

## Requirements

- Linux with Docker Engine and Docker Compose v2 (`linux/amd64` image)
- Write permission for every media library for the user set in `PUID`/`PGID` (subtitles are stored
  beside the media)
- Disk space for models: about 0.5 GB (Whisper Small) to 3 GB (Large v3), plus 2.5 GB for NLLB-200
- For GPU processing: an NVIDIA GPU, the NVIDIA Container Toolkit, and driver 580 or newer (older
  drivers run transcription on the GPU and translation on the CPU)

## Install

SubGen needs two files: `docker-compose.yaml` and `.env`.

```bash
mkdir subgen && cd subgen
curl -fsSLO https://raw.githubusercontent.com/Fahed-Alhammadi/SubGen/main/docker-compose.yaml
curl -fsSL https://raw.githubusercontent.com/Fahed-Alhammadi/SubGen/main/.env.example -o .env
chmod 600 .env
```

`docker-compose.yaml`:

```yaml
services:
  subgen:
    image: ghcr.io/fahed-alhammadi/subgen:latest
    container_name: subgen
    restart: unless-stopped
    gpus: all                       # remove this line if the host has no NVIDIA GPU
    ports:
      - "8080:8080"                 # behind a reverse proxy on this host: "127.0.0.1:8080:8080"
    env_file: .env
    volumes:
      - ./config:/config            # database, settings and Studio uploads
      - ./models:/models            # Whisper and translation models
      # Your media folders. Each one becomes a library you add in the web interface.
      - /path/to/movies:/media/movies
      - /path/to/tv:/media/tv

    # Recommended hardening. Safe to keep as is.
    security_opt: [no-new-privileges:true]
    cap_drop: [ALL]
    cap_add: [CHOWN, SETUID, SETGID]  # used only at startup to switch to PUID/PGID
```

`.env`:

```env
# User that owns your media folders. Find it with: id -u  and  id -g
PUID=1000
PGID=1000

# Admin sign-in. Password: at least 12 characters.
SUBGEN_ADMIN_USERNAME=admin
SUBGEN_ADMIN_PASSWORD=change-me-to-a-long-password
```

1. In `.env`, set a password of at least 12 characters. Set `PUID`/`PGID` to the user that owns your
   media (run `id -u` and `id -g` as that user).
2. In `docker-compose.yaml`, replace `/path/to/movies` and `/path/to/tv` with your media folders (add or
   remove lines as needed). Remove `gpus: all` on hosts without an NVIDIA GPU.
3. Start SubGen and open `http://YOUR_SERVER:8080`:

```bash
docker compose up -d
```

Nothing else needs preparing. On start, SubGen creates `config/` and `models/`, gives them to
`PUID`/`PGID`, generates its session-signing key and runs as that user, never as root. Sign-in works
over plain HTTP on your LAN and switches to HTTPS-only cookies automatically behind an HTTPS proxy.
Everything else is configured in the web interface under **Settings**.

## First run

1. **Models:** Whisper Small and NLLB-200 600M install automatically on first start (about 3 GB; jobs
   wait until they finish). On a GPU, switch to Large v3 Turbo; SubGen then offers to delete the old
   model or keep it. More in [Models and translation](models-and-translation.md).
2. **Studio:** drop a short clip to check quality before touching your library.
3. **Libraries:** add each mounted folder (the folder picker browses `/media`), choose target
   languages and formats, and select **Scan**.
4. **Queue / Overview:** follow progress, speed and ETA. Use **Edit** on any finished subtitle.

## Multiple media libraries

Mount each library below `/media`:

```yaml
services:
  subgen:
    volumes:
      - /srv/movies:/media/movies
      - /mnt/nas/television:/media/tv
      - /mnt/archive/anime:/media/anime
```

All mounts must be writable by `PUID`/`PGID`; SubGen never changes the owner of anything under
`/media`. When the media belongs to a shared group, add it with `group_add: ["<gid>"]`. NFS and SMB
shares can be mounted by the host or declared as Compose volumes. Keep share credentials out of Git.

## Configuration

Only the admin password is required. See [.env.example](../../.env.example) for the template. Everything
else is a setting in the web interface: see [Settings](settings.md).

| Variable | Purpose |
| --- | --- |
| `PUID`, `PGID` | User and group SubGen runs as (default `1000`). They own `config/`, `models/` and new subtitles |
| `SUBGEN_ADMIN_USERNAME`, `SUBGEN_ADMIN_PASSWORD` | Administrator sign-in (password at least 12 characters; username defaults to `admin`) |
| `SUBGEN_TRUSTED_PROXIES` | Reverse proxies allowed to supply the client address: addresses or ranges (default `127.0.0.1`) |
| `SUBGEN_ALLOWED_HOSTS` | Host names SubGen answers to, comma-separated (`subgen.example.com`, `*.lan`, `192.168.1.20`); other names get 400. Unset (default): any name. `localhost` always works for the health check |
| `SUBGEN_SECRET_KEY` | Session-signing key (at least 32 characters). Generated into `config/secret_key` when not set |
| `SUBGEN_SECURE_COOKIES` | `auto` (default): HTTPS-only cookies whenever the browser connects over HTTPS. `true`/`false` force it |
| `SUBGEN_TOTP_SECRET` | Enforce two-factor sign-in with this Base32 secret instead of enabling it in Settings |
| `SUBGEN_AUTO_INSTALL_MODELS` | Install the selected models when missing (default `true`; set `false` offline) |
| `SUBGEN_WORKSPACE_DIR` | Studio upload storage (default `/config/workspace`) |
| `SUBGEN_ADMIN_PASSWORD_FILE` and the other `…_FILE` variables | Read the value from a file instead, for Docker secrets. Works for `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `SECRET_KEY` and `TOTP_SECRET`; set either the variable or its `_FILE`, not both |

## Docker secrets

Keep the password out of `.env` by pointing SubGen at a secret file. The file is read at startup before
SubGen switches to `PUID`, so it may be readable by root only.

```yaml
services:
  subgen:
    # ... as above
    environment:
      SUBGEN_ADMIN_PASSWORD_FILE: /run/secrets/subgen_admin_password
    secrets: [subgen_admin_password]

secrets:
  subgen_admin_password:
    file: ./secrets/admin_password.txt   # one line; a trailing newline is ignored
```

Then remove `SUBGEN_ADMIN_PASSWORD` from `.env`. SubGen refuses to start when a variable and its `_FILE`
are both set, or when the file is missing or empty, and says which one in the log.

## Reverse proxy

- **Proxy on the same host:** publish the port on localhost only: `"127.0.0.1:8080:8080"`.
- **Proxy in another container** (Nginx Proxy Manager, Traefik, Caddy): remove `ports:`, attach SubGen
  to the proxy's Docker network, and set `SUBGEN_TRUSTED_PROXIES` to that network's range (shown by
  `docker network inspect <network>`), for example `172.18.0.0/16`. Without it, sign-in throttling sees
  every visitor as the proxy.
- Cookies switch to HTTPS-only from the `X-Forwarded-Proto` header, which these proxies send by default
  (nginx: `proxy_set_header X-Forwarded-Proto $scheme;`).
- Allow large request bodies for Studio uploads (for example `client_max_body_size 20g;` in nginx).
- Turn on HSTS at the proxy, so browsers always use HTTPS for SubGen's address. SubGen can't do it
  itself, because it can't tell whether every visitor really comes in over HTTPS. Nginx:
  `add_header Strict-Transport-Security "max-age=31536000" always;` (Caddy and Traefik have their own
  setting). Add it only once HTTPS works: browsers then refuse plain HTTP to that name for a year.
- Optionally set `SUBGEN_ALLOWED_HOSTS` to the names you open SubGen by, for example
  `subgen.example.com`. SubGen then answers only requests for those names (400 for any other), which
  stops DNS-rebinding tricks, where a web page you visit points a name it controls at your server. The
  proxy must pass the original `Host` header (nginx: `proxy_set_header Host $host;`).

## CPU and NVIDIA GPU

The provided `docker-compose.yaml` requests every NVIDIA GPU (`gpus: all`). With **Settings →
Transcription → Processing device** on Automatic, SubGen uses CUDA when a GPU is visible and the CPU
otherwise. On hosts without an NVIDIA GPU, remove `gpus: all`: Docker refuses to start a container that
asks for a GPU it can't provide.

Transcription uses CUDA 12 and local translation uses CUDA 13, which needs NVIDIA driver 580 or newer
(`nvidia-smi` shows the version). With an older driver, transcription still runs on the GPU, translation
runs on the CPU, and the log says so.

## Backup and restore

**System → Backup** downloads a consistent SQLite snapshot (settings, libraries, jobs, transcripts,
audit log). A restore is validated, staged in `/config`, and applied on restart. Backups do not
include media, subtitles or models.

Backups contain the settings, including a LibreTranslate API key and the two-factor secret. Keep them
private.

## Updating

```bash
docker compose pull
docker compose up -d
```

Read [CHANGELOG.md](../../CHANGELOG.md) before you update: it says what changed and when you need to act.
Database migrations run automatically on start. Pin a version (`ghcr.io/fahed-alhammadi/subgen:0.9`)
for reproducible deployments.

## Upgrading from 0.7 or earlier

Your existing `docker-compose.yaml` and `.env` keep working: a `user:` line is still honoured, and the
variables that moved to Settings become their starting values. To switch to the shorter files:

1. Download the new `docker-compose.yaml` and put your folders in it: the old `SUBGEN_CONFIG_PATH`,
   `SUBGEN_MODEL_PATH` and `SUBGEN_MEDIA_PATH` values become the left side of the `/config`, `/models`
   and `/media/...` lines.
2. Keep `PUID`, `PGID`, `SUBGEN_ADMIN_USERNAME` and `SUBGEN_ADMIN_PASSWORD` in `.env`; the rest can
   go, including `SUBGEN_SECRET_KEY` (SubGen then generates one in `config/secret_key`). A restart signs
   everyone out either way, so you only sign in again.
3. If Compose reports that the name `subgen` is already in use, remove the old container first with
   `docker rm -f subgen` (your data lives in the mounted folders).

If SubGen ran as root before (no `user:` line), the first start gives `config/` and `models/` back to
`PUID`/`PGID`. Subtitles written as root stay owned by root; to fix them, run
`sudo find /path/to/media -user 0 \( -name '*.srt' -o -name '*.vtt' -o -name '*.ass' \) -exec chown 1000:1000 {} +`.

Before 0.8, the device, upload, disk-space, sign-in, stable-file and log settings were environment
variables. If your `.env` still sets them, those values are the starting point shown in Settings until
you change them there.
