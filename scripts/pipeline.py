import argparse
import csv
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import wave
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SR = 44100

PRESETS = {
    "sleep": dict(
        title="Sleep Orbit", subtitle="Deep Space Ambient • 1 Hour",
        chords=[[45, 52, 59, 64], [41, 48, 53, 57], [48, 52, 55, 59], [43, 50, 55, 59]],
        chord_secs=15, noise=0.05, pulse_bpm=0, pulse_gain=0.0, arp=False,
        sky_top=(8, 12, 38), sky_bot=(2, 4, 12), accent=(140, 180, 255), moon=(220, 230, 255)),
    "focus": dict(
        title="Deep Focus", subtitle="Rain Logic • Instrumental",
        chords=[[48, 52, 55, 59], [45, 48, 52, 55], [41, 45, 48, 52], [43, 47, 50, 52]],
        chord_secs=15, noise=0.16, pulse_bpm=60, pulse_gain=0.10, arp=False,
        sky_top=(10, 26, 30), sky_bot=(3, 8, 10), accent=(120, 220, 190), moon=(210, 240, 230)),
    "nightdrive": dict(
        title="Night Drive", subtitle="Midnight Synthwave • Loops",
        chords=[[45, 52, 57], [41, 48, 53], [48, 52, 55], [43, 50, 55]],
        chord_secs=4, noise=0.02, pulse_bpm=84, pulse_gain=0.30, arp=True,
        sky_top=(38, 8, 52), sky_bot=(8, 3, 18), accent=(255, 110, 200), moon=(255, 200, 230)),
}

FALLBACK_META = {
    "sleep": {"title": "Sleep Orbit | Deep Space Ambient for Deep Sleep", "description": "Original procedural ambient pads composed for sleep and relaxation. Loop-ready, rights-clear generated audio and visuals.", "tags": ["sleep music", "ambient", "deep space", "meditation", "relaxation"]},
    "focus": {"title": "Deep Focus | Calm Rain Logic for Study and Work", "description": "Original minimal instrumental texture with soft rain noise for concentration and study. Generated procedurally, safe to loop.", "tags": ["focus music", "study music", "rain sounds", "instrumental", "concentration"]},
    "nightdrive": {"title": "Night Drive | Midnight Synthwave Loop", "description": "Original synthwave pulse loop for night drives and late-night work. Procedurally generated audio and visuals.", "tags": ["synthwave", "night drive", "retrowave", "instrumental loop"]},
}


def note_freq(note):
    return 440.0 * 2 ** ((note - 69) / 12.0)


def pad_chord(notes, seconds):
    t = np.arange(int(seconds * SR)) / SR
    sound = np.zeros_like(t)
    for freq in [note_freq(n) for n in notes]:
        for harmonic, gain in ((1, 1.0), (2, 0.45), (3, 0.18), (4, 0.07)):
            sound += gain * np.sin(2 * np.pi * freq * harmonic * t + random.uniform(0, 0.3))
    sound /= max(1, len(notes))
    fade = min(int(1.5 * SR), len(sound) // 2)
    if fade > 0:
        ramp = np.linspace(0, 1, fade) ** 1.5
        sound[:fade] *= ramp
        sound[-fade:] *= ramp[::-1]
    return sound


def rain_noise(seconds, gain):
    count = int(seconds * SR)
    white = np.random.randn(count)
    smooth = np.convolve(white, np.ones(48) / 48, mode="same") * math.sqrt(48)
    smooth = smooth / (np.max(np.abs(smooth)) + 1e-9) * gain
    fade = min(int(1.5 * SR), count // 2)
    if fade > 0:
        ramp = np.linspace(0, 1, fade)
        smooth[:fade] *= ramp
        smooth[-fade:] *= ramp[::-1]
    return smooth


def beat_pulse(total_seconds, bpm, gain):
    sound = np.zeros(int(total_seconds * SR))
    if bpm <= 0 or gain <= 0:
        return sound
    beat = 60.0 / bpm
    pos = 0.0
    while pos < total_seconds:
        start = int(pos * SR)
        length = int(0.22 * SR)
        t = np.arange(length) / SR
        freq = 110 * np.exp(-t * 18) + 42
        phase = 2 * np.pi * np.cumsum(freq) / SR
        hit = np.sin(phase) * np.exp(-t * 14) * gain
        end = min(len(sound), start + length)
        sound[start:end] += hit[:end - start]
        pos += beat
    return sound


def make_audio(preset_name, seconds):
    preset = PRESETS[preset_name]
    parts = []
    made = 0.0
    index = 0
    while made < seconds:
        chord = preset["chords"][index % len(preset["chords"])]
        part_seconds = min(preset["chord_secs"], seconds - made)
        sound = pad_chord(chord, part_seconds)
        if preset["arp"]:
            step = 60.0 / 168.0
            t = np.arange(len(sound)) / SR
            notes = chord + [n + 12 for n in chord]
            positions = (t // step).astype(int) % len(notes)
            freqs = np.array([note_freq(notes[i]) for i in positions])
            local = (t % step) / step
            sound = sound + np.sin(2 * np.pi * freqs * t) * np.exp(-local * 3.5) * 0.20
        sound = sound + rain_noise(part_seconds, preset["noise"])
        parts.append(sound)
        made += part_seconds
        index += 1

    audio = np.concatenate(parts)[:int(seconds * SR)]
    audio = audio + beat_pulse(seconds, preset["pulse_bpm"], preset["pulse_gain"])

    fade = min(int(2 * SR), len(audio) // 3)
    if fade > 0:
        ramp = np.linspace(0, 1, fade)
        joined = audio[-fade:] * (1 - ramp) + audio[:fade] * ramp
        audio = np.concatenate([audio[fade:-fade], joined])

    audio = audio / (np.max(np.abs(audio)) + 1e-9) * 0.82
    other_side = np.roll(audio, int(SR * 0.004))
    return np.column_stack([audio, other_side]).astype(np.float32)


def save_wav(path, stereo):
    data = (np.clip(stereo, -1, 1) * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SR)
        wav.writeframes(data)


def make_artwork(preset_name, path):
    preset = PRESETS[preset_name]
    strip = Image.new("RGB", (1, 1080))
    for y in range(1080):
        amount = y / 1079
        color = tuple(int(preset["sky_top"][i] * (1 - amount) + preset["sky_bot"][i] * amount) for i in range(3))
        strip.putpixel((0, y), color)
    img = strip.resize((1920, 1080)).convert("RGBA")

    draw = ImageDraw.Draw(img)
    rng = random.Random(42)
    for _ in range(1100):
        x = rng.randrange(1920)
        y = rng.randrange(810)
        size = rng.choice([1, 1, 2, 2, 3])
        draw.ellipse([x, y, x + size, y + size], fill=(255, 255, 255, rng.randrange(90, 260)))

    glow = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    mx, my = 1459, 280
    glow_draw.ellipse([mx - 170, my - 170, mx + 170, my + 170], fill=preset["moon"] + (60,))
    glow_draw.ellipse([mx - 90, my - 90, mx + 90, my + 90], fill=preset["moon"] + (255,))
    glow = glow.filter(ImageFilter.GaussianBlur(8))

    img = Image.alpha_composite(img, glow).convert("RGB")
    draw = ImageDraw.Draw(img)
    ridge = [(x, int(1080 * 0.82 + 40 * math.sin(x / 180))) for x in range(0, 1960, 40)]
    ridge += [(1920, 1080), (0, 1080)]
    draw.polygon(ridge, fill=(3, 5, 12))
    img.save(path, quality=90)


def crop_cover(img, width, height):
    scale = max(width / img.width, height / img.height)
    resized = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    left = (resized.width - width) // 2
    top = (resized.height - height) // 2
    return resized.crop((left, top, left + width, top + height))


def make_thumbnail(preset_name, image_path, thumb_path):
    preset = PRESETS[preset_name]
    img = crop_cover(Image.open(image_path).convert("RGB"), 1280, 720)

    shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
    shade_draw = ImageDraw.Draw(shade)
    shade_draw.rectangle([0, 470, 1280, 720], fill=(0, 0, 0, 130))
    img = Image.alpha_composite(img.convert("RGBA"), shade).convert("RGB")

    font_file = r"C:\Windows\Fonts\arialbd.ttf"
    if not os.path.exists(font_file):
        font_file = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    try:
        font = ImageFont.truetype(font_file, 84)
    except Exception:
        font = ImageFont.load_default()
    try:
        small_font = ImageFont.truetype(font_file, 38)
    except Exception:
        small_font = font

    draw = ImageDraw.Draw(img)
    draw.text((48, 500), preset["title"], font=font, fill=(255, 255, 255))
    draw.text((50, 620), preset["subtitle"], font=small_font, fill=preset["accent"])
    img.save(thumb_path, quality=92)


def ask_gemini(preset_name, seconds):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None, "fallback-no-key"
    model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash").strip()
    preset = PRESETS[preset_name]
    prompt = (f"Write YouTube metadata for an original {seconds}s {preset_name} ambient music loop titled '{preset['title']}'. "
              "Reply with ONLY JSON: {\"title\": str, \"description\": str, \"tags\": [str,...]}. No markdown.")
    try:
        import requests
        response = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=45)
        response.raise_for_status()
        text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        text = re.sub(r"```(?:json)?|```", "", text).strip()
        data = json.loads(text)
        if all(k in data for k in ("title", "description", "tags")):
            return data, f"gemini:{model}"
    except Exception as e:
        return None, f"fallback-error:{type(e).__name__}"
    return None, "fallback-format"


def find_tool(name):
    path = shutil.which(name)
    if path:
        return path
    try:
        import imageio_ffmpeg
        if name == "ffmpeg":
            return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    return name


def run_command(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        shown = " ".join(str(part) for part in cmd[:3])
        raise RuntimeError(f"command failed ({shown}...):\n{result.stderr[-1200:]}")
    return result


def render_video(ffmpeg, image_path, wav_path, video_path, seconds):
    frames = int(seconds * 24)
    video_filter = (f"scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
                    f"zoompan=z='min(zoom+0.0012,1.45)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1280x720:fps=24,format=yuv420p")
    run_command([ffmpeg, "-y", "-loop", "1", "-i", str(image_path), "-i", str(wav_path),
                 "-vf", video_filter, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                 "-c:v", "libx264", "-preset", "medium", "-crf", "23",
                 "-c:a", "aac", "-b:a", "160k", "-shortest", str(video_path)])


def check_video(video_path, seconds):
    errors = []
    if not video_path.exists() or video_path.stat().st_size < 300000:
        return False, ["output missing or too small"]

    try:
        result = run_command([find_tool("ffprobe"), "-v", "error", "-show_entries", "format=duration,size",
                              "-show_entries", "stream=codec_type,width,height", "-of", "json", str(video_path)])
        info = json.loads(result.stdout)
        duration = float(info["format"]["duration"])
        kinds = [stream["codec_type"] for stream in info["streams"]]
        if abs(duration - seconds) > 4:
            errors.append(f"duration {duration:.1f}s != expected ~{seconds}s")
        if "audio" not in kinds or "video" not in kinds:
            errors.append(f"streams={kinds}")
    except Exception:
        try:
            result = subprocess.run([find_tool("ffmpeg"), "-i", str(video_path)], capture_output=True, text=True)
            info = result.stderr
            match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
            if not match:
                errors.append("could not read duration")
            else:
                duration = int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))
                if abs(duration - seconds) > 4:
                    errors.append(f"duration {duration:.1f}s != expected ~{seconds}s")
            if "Audio:" not in info or "Video:" not in info:
                errors.append("missing audio/video stream")
        except Exception as e:
            errors.append(f"qc unavailable: {e}")

    return len(errors) == 0, errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preset", required=True, choices=list(PRESETS))
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--no-metadata-api", action="store_true", help="skip Gemini, use templates")
    args = parser.parse_args()

    start = time.time()
    preset = PRESETS[args.preset]
    job_id = datetime.now(timezone.utc).strftime("job_%Y%m%d_%H%M%S")

    out_dir = ROOT / "outputs" / args.preset / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = ROOT / "assets"
    assets_dir.mkdir(exist_ok=True)

    image_path = assets_dir / f"{args.preset}.jpg"
    if not image_path.exists():
        make_artwork(args.preset, image_path)
        artwork_source = "generated-starfield"
    else:
        artwork_source = "your asset image"

    wav_path = out_dir / "audio.wav"
    video_path = out_dir / "final.mp4"
    thumb_path = out_dir / "thumb.jpg"

    save_wav(wav_path, make_audio(args.preset, args.seconds))
    make_thumbnail(args.preset, image_path, thumb_path)
    render_video(find_tool("ffmpeg"), image_path, wav_path, video_path, args.seconds)

    passed, errors = check_video(video_path, args.seconds)

    if args.no_metadata_api:
        metadata = FALLBACK_META[args.preset]
        metadata_source = "fallback-template"
    else:
        metadata, metadata_source = ask_gemini(args.preset, args.seconds)
        if metadata is None:
            metadata = FALLBACK_META[args.preset]

    manifest = {
        "job_id": job_id,
        "preset": args.preset,
        "title": preset["title"],
        "seconds_target": args.seconds,
        "render_seconds": round(time.time() - start, 1),
        "files": {"audio": str(wav_path.name), "video": str(video_path.name), "thumb": str(thumb_path.name)},
        "artwork_source": artwork_source,
        "metadata": metadata,
        "metadata_source": metadata_source,
        "qc_pass": passed,
        "qc_errors": errors,
        "rights": "Procedural original audio (code-generated, no samples); artwork: own/generated image",
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }

    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))

    jobs_file = ROOT / "outputs" / "jobs.csv"
    is_new = not jobs_file.exists()
    with open(jobs_file, "a", newline="") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["timestamp", "job_id", "preset", "seconds", "render_seconds", "qc_pass", "metadata_source", "rights"])
        writer.writerow([manifest["created_utc"], job_id, args.preset, args.seconds,
                         manifest["render_seconds"], passed, metadata_source, "original/procedural"])

    print(json.dumps(manifest))
    print(f"DONE preset={args.preset} qc_pass={passed} out={out_dir}", file=sys.stderr)


if __name__ == "__main__":
    main()
