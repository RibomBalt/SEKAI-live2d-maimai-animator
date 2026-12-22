#!/usr/bin/env bash
# Render the general demo or a short review of a specific playing technique.
set -euo pipefail
suffix=-v2
model=v2-unit
topic=demo
for option in "$@"; do
  case "$option" in
    --legacy) suffix=''; model=15nene-unit ;;
    --shoulder) topic=shoulder ;;
    --launch) topic=launch ;;
    --technique) topic=technique ;;
    *) echo "usage: bash scripts/demo.sh [--legacy] [--shoulder|--launch|--technique]" >&2; exit 2 ;;
  esac
done
out="artifacts/videos/$topic-$model.mp4"
mkdir -p tmp artifacts/videos
work=$(mktemp -d tmp/maimai-demo.XXXXXXXX)
pids=()
inputs=()
audio=''
parts=''
frames=0
wait_for_clips() {
  local result=0 pid
  for pid in "${pids[@]}"; do wait "$pid" || result=$?; done
  if ((result)); then exit "$result"; fi
  pids=()
}
render_clip() {
  local i=$((${#inputs[@]}/4))
  uv run maimai video "$1$suffix" --start "$2" --seconds "$3" -o "$work/$i.mp4" &
  pids+=("$!")
  inputs+=(-threads 2 -i "$work/$i.mp4")
  audio+="[$i:a]atrim=end=$3[a$i];"
  parts+="[$i:v][a$i]"
  frames=$((frames + 60*$3))
  if ((${#pids[@]} == 2)); then wait_for_clips; fi
}
if [[ "$topic" == technique ]]; then
  render_clip tsunagite-d6 119.75 6
  render_clip tsunagite-d6 49.25 3
  render_clip umiyuri-d5 6.75 3
  render_clip 7-wonders-d5 110.25 3
elif [[ "$topic" == launch ]]; then
  render_clip 7-wonders-d5 4.25 3
  render_clip tsunagite-d6 9.75 2
  render_clip umiyuri-d5 31.5 2
  render_clip 7-wonders-d5 21.75 2
elif [[ "$topic" == shoulder ]]; then
  render_clip 7-wonders-d5 1.75 4
  render_clip 7-wonders-d5 110.25 7
else
  render_clip tsunagite-d6 119.75 5
  render_clip 7-wonders-d5 34.75 6
  render_clip tsunagite-d6 135.9 6
  render_clip umiyuri-d5 122 5
  render_clip tsunagite-d6 31 4
fi
wait_for_clips
count=$((${#inputs[@]}/4))
ffmpeg -loglevel error -y "${inputs[@]}" \
  -filter_complex "${audio}${parts}concat=n=$count:v=1:a=1[v][a]" \
  -map '[v]' -map '[a]' -c:v libx264 -threads 6 -preset veryfast -r 60 -crf 17 \
  -c:a aac -b:a 192k -movflags +faststart "$work/demo.mp4"
ffprobe -v error -show_entries stream=width,height,codec_name,duration,nb_frames,r_frame_rate -of compact "$work/demo.mp4"
test "$(ffprobe -v error -select_streams v:0 -show_entries stream=nb_frames -of default=noprint_wrappers=1:nokey=1 "$work/demo.mp4")" = "$frames"
ffmpeg -nostdin -v error -xerror -threads 3 -i "$work/demo.mp4" -f null -
mv "$work/demo.mp4" "$out"
rm "$work"/[0-9]*.mp4
rmdir "$work"
echo "$out"
