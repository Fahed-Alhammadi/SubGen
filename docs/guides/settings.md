# Settings

Settings are edited in the web interface under **Settings**, stored in the database and apply without a restart.
Only sign-in and setup values that are needed before SubGen starts are environment variables: see
[Configuration](install.md#configuration).

## Defaults

| Group | Setting | Default |
| --- | --- | --- |
| Transcription | Processing device / compute type | Automatic (GPU when visible; float16 on GPU, int8 on CPU) |
| | Spoken language | Detect automatically |
| | Preferred audio tracks | Default track |
| | Beam size / batch size | 5 / auto (8 on GPU) |
| | Skip silence (VAD), filter hallucinations | On |
| | Speech detection threshold | 0.35 (lower keeps quieter speech) |
| | Boost quiet speech, focus on the dialogue channel | On |
| | Vocabulary prompt | Empty |
| | Unload models when idle | 15 min (0 keeps them loaded) |
| Segmentation | Characters per line / lines | 42 / 2 (about 19 for CJK) |
| | Subtitle duration | 1.0 to 6.0 s, 80 ms gap, 250 ms linger |
| Translation | Provider | Local Hugging Face model |
| Scanning | Interval | 30 min |
| | Wait for copies to finish | 60 s unchanged |
| | Skip existing / embedded subtitles | On / Off |
| | Ignore files containing | `sample, trailer, featurette` |
| Output | ASS font, UTF-8 BOM for SRT | Arial 56 / Off |
| Workspace | Keep Studio uploads / largest upload | 72 h / 20480 MB |
| System | Keep free disk space / log detail | 1024 MB / Info |
| Security | Two-factor sign-in | Off |
| | Stay signed in / failed sign-ins allowed / block period | 24 h / 5 / 300 s |

Individual jobs can override the spoken language, audio track and vocabulary prompt.

## Two-factor sign-in

Turn it on in **Settings → Security**: add the setup key to an authenticator app and confirm one six-digit code. From then
on, sign-in asks for a code after the password. Setting `SUBGEN_TOTP_SECRET` forces it instead; it can then
not be turned off in the web interface.

## Settings that used to be environment variables

Before 0.8, the device, upload, disk-space, sign-in, stable-file and log settings were environment
variables. If your `.env` still sets them, those values are the starting point shown in Settings until
you change them there.
