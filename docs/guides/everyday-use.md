# Everyday use

What each page of SubGen is for, and where the subtitles end up.

## Libraries

Add each folder you mounted below `/media` as a library (the folder picker browses `/media`). Each library has its
own target languages and formats (SRT, ASS, WebVTT). **Scan** looks for media without subtitles in those languages
and queues them; scans also run on their own every 30 minutes.

- Languages that already have subtitles are skipped: external sidecars in any common naming
  (`Movie.eng.srt`, `Movie.English.sdh.srt`) and, if you turn it on, embedded tracks. Existing subtitles are
  never used as a source: SubGen always generates from the audio.
- In files with several audio tracks, SubGen picks one by your language preference and passes its language tag
  to Whisper.
- Files whose name contains an ignore pattern (`sample, trailer, featurette`) are left out. Files still being
  copied are left alone until they stop changing.
- Media that was deleted is removed from SubGen's list, but only when a scan found at least one file, so an
  unmounted share never looks empty.
- Failed or cancelled jobs, and subtitles you deleted in SubGen, are not queued again by a scan.

The library page lists every file with its subtitles. **Generate** queues one file, with a choice of audio track
and spoken language.

## Studio

Drop any video or audio file in **Studio** and download subtitles. No library is needed. Uploads are deleted after
72 hours (**Settings → Workspace**). Studio is a good place to try a model or a setting on a short clip before you
scan a whole library.

## Queue and Overview

**Overview** shows the job being subtitled right now on a media timeline (playhead, timecodes and pipeline steps),
what runs next, recent results and the last 24 hours at a glance.

**Queue** has status filters, search, and bulk cancel, retry, priority and clear. Each job shows one main action;
everything else, priority included, is in its details. A failed job shows its error there.

Jobs run one at a time, in priority order.

## Subtitle editor

**Edit** on a finished subtitle opens the editor: a video preview with live captions, timecode editing, split and
merge, a timing shift for the whole file, find and replace, and readability warnings (reading speed, line length,
overlaps). Saving writes the file in place.

## Subtitle naming

Subtitles are written beside the media with the language code in the name, which is the naming Plex, Jellyfin and
Emby look for:

```text
Movie Name (2026).mkv
Movie Name (2026).ar.srt
Movie Name (2026).en.vtt
Movie Name (2026).fr.ass
```

Every write is atomic: a player never sees a half-written file.

## Right-to-left languages

Arabic and other right-to-left subtitles get a direction mark on each line, so punctuation stays on the right
side in players that assume left-to-right. Arabic subtitles written before 0.5 keep the old line direction until
they are generated again or saved in the editor.

## System and About

**System** shows the runtime (version included), the GPUs, storage and the audit log, and has backup and restore.
**About SubGen**, at the end of the Settings menu, has the version with one-click copy, links to help and the
release notes, and the license texts of SubGen and of the fonts and Python packages it ships, readable offline.
