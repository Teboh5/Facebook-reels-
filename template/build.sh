#!/usr/bin/env bash
# Usage: WORK=/path/to/episode_dir bash template/build.sh OUTPUT.mp4
# WORK must contain script.json and render.py (copied from template/ and adapted).
set -euo pipefail
: "${WORK:?set WORK}"; OUT="$1"
HERE="$(cd "$(dirname "$0")" && pwd)"
export MODELS="${MODELS:-/home/claude/tts}"
# 1) free voice model (Apache-2.0), downloaded once per machine
mkdir -p "$MODELS"
for f in voices-v1.0.bin kokoro-v1.0.onnx; do
  [ -s "$MODELS/$f" ] || curl -sL -o "$MODELS/$f" "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/$f"
done
python3 -c "import kokoro_onnx, soundfile" 2>/dev/null || pip install -q --break-system-packages kokoro-onnx soundfile
# 2) voiceover + timeline
( cd "$WORK" && WORK="$WORK" python3 "$HERE/tts.py" 1.05 )
# 3) render video in parallel chunks
N=$(python3 -c "import json;print(int(round(json.load(open('$WORK/timeline.json'))['total']*30)))")
K=$(nproc); [ "$K" -gt 8 ] && K=8
rm -f "$WORK"/c*.mp4 "$WORK/list.txt"
for i in $(seq 0 $((K-1))); do
  a=$(( N*i/K )); b=$(( N*(i+1)/K ))
  echo "file 'c$i.mp4'" >> "$WORK/list.txt"
  WORK="$WORK" python3 "$WORK/render.py" chunk $a $b "$WORK/c$i.mp4" &
done
wait
for i in $(seq 0 $((K-1))); do [ -s "$WORK/c$i.mp4" ] || { echo "chunk $i failed"; exit 1; }; done
# 4) mux with loudness-normalised voice
ffmpeg -y -loglevel error -i "$WORK/vo.wav" -af loudnorm=I=-14:TP=-1.5,aresample=44100 -c:a aac -b:a 160k "$WORK/vo.m4a"
ffmpeg -y -loglevel error -f concat -safe 0 -i "$WORK/list.txt" -i "$WORK/vo.m4a" -map 0:v -map 1:a -c copy -shortest -movflags +faststart "$OUT"
ffprobe -v error -show_entries format=duration -of csv=p=0 "$OUT"
