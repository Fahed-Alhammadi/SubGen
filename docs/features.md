# Everything SubGen does

The full list. The [README](../README.md) has the short version.

## Subtitle quality

- Word-timestamp re-segmentation: every cue respects max characters per line, max lines, and minimum
  and maximum on-screen time. Breaks prefer sentence ends, clauses and pauses.
- Balanced two-line wrapping with CJK and Thai awareness, minimum gaps, no overlaps, and a short linger
  after speech.
- Dialogue that is easy to miss is kept: surround audio is mixed towards the centre (dialogue)
  channel, quiet speech and whispers are boosted, and voice detection is tuned for film dialogue.
- Subtitles start when the voice does: the audio track's start delay is kept, and word times are
  pulled onto the speech edges found by voice detection.
- Hallucination filtering removes "Thanks for watching", subtitle credits and repetition loops
  invented by Whisper during silence or music, one sentence at a time, so real lines around them stay.
- Translation runs on sentence-sized units and is redistributed across the original cue timings, so
  translated subtitles stay in sync.
- Translated lines keep sensible casing and punctuation (French keeps its space before `; : ! ?`), and
  Arabic-script targets drop vowel marks.
- Right-to-left subtitles get a direction mark per line, so punctuation stays on the correct side.

## Fast and local

- Transcribe once, translate many: transcripts are cached, so extra languages and formats skip
  Whisper entirely. Formats of the same language are written together.
- Batched GPU inference (3 to 6 times faster on NVIDIA). CPU int8 inference on any
  x86-64 server.
- Local translation with NLLB-200, M2M100 or Marian/OPUS-MT models, or self-hosted Ollama /
  LibreTranslate. Nothing is sent to a cloud service.
- Models are unloaded after a set idle time, which frees GPU memory for other containers.

## Libraries

- Unlimited libraries, each with its own target languages and SRT / ASS / WebVTT formats.
- Skips languages that already have subtitles: external sidecars in any common naming
  (`Movie.eng.srt`, `Movie.English.sdh.srt`) and, optionally, embedded tracks.
- Picks the right audio track in multi-audio files by language preference and passes its language
  tag to Whisper.
- Ignore patterns (`sample, trailer`), protection for files still being copied, safe pruning of
  deleted media that never wipes an unmounted share.
- Failed jobs and subtitles you deleted are never queued again by a scan.

## Tools

- **Overview:** the job being subtitled right now shown as a media timeline (playhead, timecodes and
  pipeline steps), what runs next, recent results and the last 24 hours at a glance.
- **Studio:** drag and drop any video or audio file and download subtitles. No library needed.
- **Subtitle editor:** video preview with live captions, timecode editing, split/merge, timing shift,
  find and replace, and readability warnings (reading speed, line length, overlaps).
- **Models:** one table per model type with the model in use first, default models installed on first
  start, one-click installs, Hugging Face search, download progress, and an offer to delete the old
  model when you switch.
- **Queue:** status filters, search, bulk cancel/retry/priority/clear, one clear action per job with
  everything else in its details, and per-file generation with audio-track and language overrides.
- Settings editor generated from the server's settings schema (pipeline, device, limits and sign-in
  protection, applied without a restart), provider connection tests, an audit log, and database backup
  and restore.
- **About SubGen** (at the end of the Settings menu): version with one-click copy, help, feedback,
  website, release notes, and the license texts of SubGen and of the fonts and Python packages it
  ships, readable offline.
- Interface set in Atkinson Hyperlegible, a typeface designed for legibility, bundled so it works
  offline; light and dark themes, keyboard navigable, and usable on a phone.
- A JSON API for everything the web interface does: [API.md](API.md).

## Security

- Single administrator with Argon2 password hashing, optional two-factor sign-in (TOTP, turned on from
  **Settings → Security**), login throttling, and session revocation.
- CSRF tokens on every change, a strict Content-Security-Policy (no inline scripts or styles), and
  path confinement for every file operation.
- Runs as your `PUID`/`PGID`, never root, with no Linux capabilities and `no-new-privileges`.
- Optional list of allowed host names against DNS rebinding.
- Secrets can come from files (`…_FILE`), for Docker secrets.

## Simple setup

- A short compose file and an `.env` where only the admin password is required. SubGen prepares its
  folders, generates its own session key, and picks HTTPS-only cookies automatically behind HTTPS.
- One image for CPU and NVIDIA GPUs.

## Known limitations

- The image is built for `linux/amd64` only. GPU support is NVIDIA only.
- One job runs at a time, in one process. Running several workers or two containers on one `/config` is not
  supported.
- One administrator account; there are no other users or roles.
- CI has no GPU: every release is tested on CPU, and the NVIDIA path is checked by hand on an RTX 4060.
- Timing and whisper handling were measured on synthetic test scenes, not on a large set of real films.
- Arabic subtitles written before 0.5 keep the old line direction until they are generated again or saved in the
  editor.
