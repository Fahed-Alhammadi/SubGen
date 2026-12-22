# How SubGen works

What happens to a media file between the scan and the finished subtitle, and how the parts of SubGen fit together.

## From audio to subtitle

```text
media file ─► ffprobe ─► choose audio track ─► ffmpeg (dialogue mix, keep start delay,
               boost quiet speech, 16 kHz mono) ─► voice detection ─► speech clips (up to 30 s)
           ─► faster-whisper (word timestamps) ─► snap words to speech ─► transcript cache
           ─► clean hallucinations ─► re-segment into readable cues
           ─► translate sentence units (if target ≠ spoken language)
           ─► balance lines, fix timing ─► atomic write: Movie.ar.srt / .ass / .vtt
```

1. **Audio.** ffprobe lists the audio tracks and SubGen picks one by your language preference. ffmpeg turns it
   into 16 kHz mono. On the way, surround tracks are mixed towards the centre (dialogue) channel, quiet speech
   and whispers are raised, and a late start of the audio track is kept, so cue times match the video.
2. **Speech.** Silero voice detection finds where people speak. Those regions, padded and joined, go to
   faster-whisper as clips of up to 30 seconds, batched on a GPU. Whisper returns words with their times; word
   edges that fall in silence are pulled onto the speech found by voice detection.
3. **Cache.** The transcript is stored with a key made of the model, the settings that change the result and the
   file's size and time. Another language or format of the same file skips Whisper.
4. **Clean up.** Lines that Whisper invents during silence or music ("Thanks for watching", subtitle credits,
   repetition loops) are removed one sentence at a time, so real lines next to them stay.
5. **Cues.** Words are cut into cues at sentence ends, clauses and pauses, within the line length, line count and
   on-screen time you set, and wrapped into balanced lines.
6. **Translation.** When the target language is not the spoken one, sentence-sized units (up to 160 characters,
   never across a Whisper segment) are translated and spread back over the original cue times, so the
   translation stays in sync.
7. **Write.** The file is written atomically beside the media.

## Inside the container

```text
Browser ──HTTPS──► reverse proxy ──► SubGen container
                                      ├─ Web UI + JSON API (FastAPI)
                                      ├─ Scheduler (library scans, upload expiry)
                                      ├─ Worker (one job at a time; models unloaded when idle)
                                      └─ SQLite (jobs, settings, transcripts, audit)
                                             │
                          /media (libraries)  /models  /config
```

SubGen is one process with one worker thread. Jobs run strictly one after another, in priority order. Running
several workers, or two containers on one `/config`, is not supported.

## What it contacts

- **Hugging Face**, when you search for or install a model, when a model in use is missing (on first start,
  for example), and once for an OPUS-MT model installed before 0.9.9, to fetch its safetensors copy. Set
  `SUBGEN_AUTO_INSTALL_MODELS=false` and copy models in by hand for a server without internet.
- **Ollama or LibreTranslate**, only if you choose one of them as the translation provider, at the address you
  enter.

Nothing else. Speech and translation run on your server, and SubGen sends no usage data anywhere.

## Security

- Single administrator with Argon2 password hashing, optional two-factor sign-in (TOTP), login throttling and
  session revocation. Logout revokes all sessions.
- Session-bound CSRF tokens on every change, a strict Content-Security-Policy (no inline scripts or styles), and
  every file operation confined to its library, the media root or the Studio workspace.
- The container starts as root only to give `/config` and `/models` to `PUID`/`PGID`, then runs SubGen as that
  user with no Linux capabilities at all. The provided compose file also drops every capability except the three
  that startup step needs, enables `no-new-privileges`, and never mounts the Docker socket. Starting the
  container with `user: "1000:1000"` instead skips the step entirely.

More in [SECURITY.md](../../SECURITY.md).
