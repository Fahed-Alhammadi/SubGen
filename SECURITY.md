# Security Policy

SubGen has read and write access to your media folders, so security reports get priority. Thank you for helping
keep SubGen and its users safe.

## Supported versions

Only the latest release gets security fixes. Please update before you report, and check that the problem still
exists there.

| Product | Supported | Where to get it |
|---|---|---|
| Server (container image) | Latest release | `ghcr.io/fahed-alhammadi/subgen:latest`, notes in [CHANGELOG.md](CHANGELOG.md) |

Update with `docker compose pull && docker compose up -d`.

## Reporting a vulnerability

**Please don't open a public issue for security problems.**

Report it privately through GitHub:
[**Report a vulnerability**](https://github.com/Fahed-Alhammadi/SubGen/security/advisories/new)
(Security tab → *Report a vulnerability*). Only the maintainer can see it.

Please include:

- the version (shown on the **System** page, and at start: `docker logs subgen | grep started`);
- what an attacker can do, and what access they need (none, network access to the port, the admin account);
- steps to reproduce, ideally against a fresh test container;
- any proof-of-concept code, requests or media files.

Please **don't** include real passwords, session cookies, server addresses or your own media. Test only against
servers you own.

## What happens next

- You get an answer within a few days, saying whether the report is confirmed.
- Confirmed issues are fixed in a new release, usually together with a GitHub security advisory. Fixes are listed in
  [CHANGELOG.md](CHANGELOG.md), with a note when admins must act before or after updating.
- With your permission, you're credited in the advisory.
- Please keep the details private until a fixed release is out.

## Scope

In scope:

- the server: JSON API, sign-in (password, two-factor codes, sessions, login throttling), file access inside the
  libraries, media root and Studio workspace, uploads, backup and restore;
- the web interface served by the server;
- processing of media and subtitle files (a crafted file that escapes its library or runs code);
- model downloads and the translation providers' connections;
- the container image and its start-up script (`docker/entrypoint.sh`);
- the workflows in this repository that build and publish the image.

Out of scope:

- problems that need the admin account to harm the same server (the admin already controls it);
- servers that ignore the setup advice below, for example reachable from the internet over plain HTTP, or with
  `SUBGEN_TRUSTED_PROXIES` set to a range that includes untrusted clients;
- models you install yourself from Hugging Face, and the Ollama or LibreTranslate servers you connect;
- your reverse proxy, TLS setup or operating system;
- denial of service through sheer traffic volume, or through media files you add yourself;
- reports from automated scanners without a working example.

## Running SubGen safely

SubGen is self-hosted, so the admin's setup matters as much as the code:

- **Use HTTPS for anything beyond your LAN.** Put SubGen behind a reverse proxy with TLS (see *Reverse proxy* in the
  [install guide](docs/guides/install.md#reverse-proxy)). Cookies become HTTPS-only automatically. Turn on HSTS at the proxy once HTTPS works.
- **Name the addresses you use.** `SUBGEN_ALLOWED_HOSTS` makes SubGen refuse requests for any other host name,
  which blocks DNS-rebinding tricks from web pages you visit.
- **Don't expose the HTTP port directly.** With the proxy on the same host, publish it only there:
  `"127.0.0.1:8080:8080"` in the ports line of `docker-compose.yaml`. With the proxy on a Docker network, set
  `SUBGEN_TRUSTED_PROXIES` to that network's range and nothing wider.
- **Set a long, unique `SUBGEN_ADMIN_PASSWORD`** in `.env` before the first start.
- **Turn on two-factor sign-in** in **Settings → Security**.
- **Keep the hardened container settings** from `docker-compose.yaml` (`cap_drop: [ALL]`, the three `cap_add`
  capabilities, `no-new-privileges`), and never mount the Docker socket.
- **Mount only the media folders SubGen needs.** It writes subtitles next to your media, so it needs write access
  there, but nowhere else.
- **Keep SubGen updated**, and read the changelog before you update.
- **Keep backups and `.env` private.** Backups contain the settings, including a LibreTranslate API key and the
  two-factor secret; `.env` holds the admin password.
