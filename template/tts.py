import json, sys, os, numpy as np, soundfile as sf
WORK = os.environ.get("WORK", os.path.dirname(os.path.abspath(__file__)))
MODELS = os.environ.get("MODELS", "/home/claude/tts")
from kokoro_onnx import Kokoro

SPEED = float(sys.argv[1]) if len(sys.argv) > 1 else 1.05
VOICE = "am_fenrir"
P = json.load(open(os.path.join(WORK, "script.json")))  # [[section, spoken_text, caption_text_or_null], ...]
k = Kokoro(os.path.join(MODELS, "kokoro-v1.0.onnx"), os.path.join(MODELS, "voices-v1.0.bin"))
sr = 24000
audio, t, out, prev = [], 0.35, [], None
audio.append(np.zeros(int(sr * 0.35), np.float32))
for sec, say, show in P:
    a, sr = k.create(say, voice=VOICE, speed=SPEED, lang="en-us")
    # trim leading/trailing near-silence
    idx = np.where(np.abs(a) > 0.01)[0]
    a = a[max(0, idx[0] - 240): idx[-1] + 480].astype(np.float32)
    gap = 0.28 if (prev and prev != sec) else 0.1
    if prev is not None:
        audio.append(np.zeros(int(sr * gap), np.float32)); t += gap
    d = len(a) / sr
    out.append({"sec": sec, "text": show or say, "start": round(t, 3), "end": round(t + d, 3)})
    audio.append(a); t += d; prev = sec
audio.append(np.zeros(int(sr * 1.4), np.float32)); t += 1.4
sf.write(os.path.join(WORK, "vo.wav"), np.concatenate(audio), sr)
words = sum(len(p["text"].split()) for p in out)
json.dump({"phrases": out, "total": round(t, 3)}, open(os.path.join(WORK, "timeline.json"), "w"), indent=1)
print("total", round(t, 2), "words", words, "wps", round(words / (out[-1]["end"] - out[0]["start"]), 2))
