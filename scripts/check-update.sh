#!/usr/bin/env bash
# Checks a built image the way an existing install meets it: the version before writes the data, then the new image starts
# on it. Used by container.yaml before the release tags are set; also runs by hand on a Linux machine with Docker.
#
#   scripts/check-update.sh <image before> <new image> <expected new version>
#
# Needs docker, curl, jq and espeak-ng (it speaks the test film). DROP_OLD=1 deletes the old image after its part, for
# small disks. Everything it makes is called subgen-update-* and is removed at the end.
set -euo pipefail

old="$1" new="$2" version="$3"
model=Systran/faster-whisper-tiny
second_model=Systran/faster-whisper-tiny.en
password=update-check-password
name=subgen-update-check
base=http://127.0.0.1:18082
work="$(mktemp -d)"

cleanup() {
  code=$?
  [ "$code" = 0 ] || docker logs --tail 60 "$name" 2>&1 || true
  docker rm -fv "$name" >/dev/null 2>&1 || true
  docker volume rm subgen-update-config subgen-update-models >/dev/null 2>&1 || true
  rm -rf "$work" 2>/dev/null || sudo rm -rf "$work"
}
trap cleanup EXIT

fail() { echo "::error::$*"; exit 1; }

start() { # image
  docker run -d --name "$name" -p 127.0.0.1:18082:8080 --cap-drop ALL --cap-add CHOWN --cap-add SETUID --cap-add SETGID \
    --security-opt no-new-privileges:true -e PUID="$(id -u)" -e PGID="$(id -g)" \
    -e SUBGEN_ADMIN_PASSWORD="$password" -e SUBGEN_AUTO_INSTALL_MODELS=false \
    -v subgen-update-config:/config -v subgen-update-models:/models -v "$work/media:/media" "$1" >/dev/null
  ready
}

ready() {
  for _ in {1..60}; do
    if curl -fsS "$base/health" >/dev/null 2>&1; then sign_in; return; fi
    sleep 1
  done
  fail "SubGen did not start"
}

sign_in() {
  curl -fsS -c "$work/jar" -d username=admin -d password="$password" "$base/api/login" >/dev/null
  csrf="$(awk '$6 == "subgen_csrf" { print $7 }' "$work/jar")"
}

api() { # method path [json]
  curl -fsS -b "$work/jar" -H "x-csrf-token: $csrf" -H 'content-type: application/json' -X "$1" ${3:+-d "$3"} "$base$2"
}

expect() { # what, wanted, got
  [ "$2" = "$3" ] || fail "$1: expected '$2', got '$3'"
  echo "ok: $1"
}

download() { # model
  api POST /api/models/download "{\"kind\":\"whisper\",\"repo_id\":\"$1\"}" >/dev/null
  for _ in {1..90}; do
    if api GET /api/models | jq -e --arg m "$1" 'any(.installed[]; .repo_id == $m)' >/dev/null; then
      echo "ok: downloaded $1"; return
    fi
    sleep 2
  done
  api GET /api/models | jq .downloads
  fail "$1 was not downloaded"
}

finished() { # job id
  local state
  for _ in {1..120}; do
    state="$(api GET "/api/jobs/$1")"
    case "$(jq -r .status <<<"$state")" in
      completed) return ;;
      failed | cancelled) fail "job $1: $(jq -r .error <<<"$state")" ;;
    esac
    sleep 1
  done
  fail "job $1 did not finish"
}

subtitle_is_right() { grep -qi market "$work/media/film.en.srt" || { cat "$work/media/film.en.srt"; fail "the subtitle does not hold the spoken words"; }; }

mkdir -p "$work/media"
espeak-ng -v en-us -s 140 -w "$work/speech.wav" "Good morning. The weather is beautiful today. We are going to the market to buy some bread."

echo "== $old writes the data"
docker run --rm --entrypoint ffmpeg --user "$(id -u):$(id -g)" -v "$work:/work" "$old" -v error -f lavfi -i color=c=black:s=320x180:r=10 \
  -i /work/speech.wav -shortest -c:v libx264 -c:a aac /work/media/film.mp4
touch -d '2 hours ago' "$work/media/film.mp4"
start "$old"
download "$model"
api POST /api/models/select "{\"kind\":\"whisper\",\"repo_id\":\"$model\"}" >/dev/null
api PUT /api/settings '{"values":{"source_language":"en","max_line_chars":37}}' >/dev/null
library="$(api POST /api/libraries '{"name":"Update check","path":"/media","languages":["en"],"formats":["srt"]}' | jq -r .id)"
api POST "/api/libraries/$library/scan" >/dev/null
first="$(api GET '/api/jobs?sort=oldest' | jq -er '.items[0].id')"
finished "$first"
subtitle_is_right
cues="$(api GET "/api/subtitles/$first" | jq -c .cues)"
docker stop -t 20 "$name" >/dev/null
docker rm "$name" >/dev/null
if [ "${DROP_OLD:-}" = 1 ]; then docker rmi "$old" >/dev/null; fi

has_the_data() {
  expect "version" "$version" "$(api GET /api/session | jq -r .version)"
  expect "library" "Update check" "$(api GET /api/libraries | jq -r '.[0].name')"
  expect "changed setting" 37 "$(api GET /api/settings | jq -r .values.max_line_chars)"
  expect "selected model" "$model true" "$(api GET /api/models | jq -r '.selected[] | select(.kind == "whisper") | "\(.repo_id) \(.installed)"')"
  expect "finished job" completed "$(api GET "/api/jobs/$first" | jq -r .status)"
}

echo "== $new starts on it"
start "$new"
has_the_data
expect "subtitle in the editor" "$cues" "$(api GET "/api/subtitles/$first" | jq -c .cues)"

echo "== $new makes a subtitle"
download "$second_model"
api POST /api/system/cache/clear >/dev/null # else the job reuses the old transcript
rm "$work/media/film.en.srt"
job="$(api POST "/api/jobs/$first/regenerate" | jq -er .id)"
finished "$job"
subtitle_is_right
echo "ok: new subtitle"

echo "== after a restart"
docker restart -t 20 "$name" >/dev/null
ready
has_the_data
expect "new job" completed "$(api GET "/api/jobs/$job" | jq -r .status)"
echo "The update from $old to $new works."
