import os
import re
import subprocess
import requests
import whisper
from io import BytesIO
from PIL import Image

os.makedirs("pics", exist_ok=True)

# Format User-Agent resmi sesuai kebijakan Wikimedia (menyertakan URL repo kamu)
headers = {
    "User-Agent": "AutoShortsBot/1.0 (https://github.com/kikibonter1411-source/auto-shorts)"
}

img_files = []
seen = set()
idx = 1

# Jalur 1: Ambil gambar langsung dari artikel Wikipedia Sepultura, Andreas Kisser, Derrick Green
wiki_titles = [
    "Sepultura",
    "Andreas_Kisser",
    "Derrick_Green",
    "Eloy_Casagrande",
    "Paulo_Jr."
]

for title in wiki_titles:
    try:
        r = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "format": "json",
                "titles": title,
                "generator": "images",
                "gimlimit": 15,
                "prop": "imageinfo",
                "iiprop": "url|size",
                "iiurlwidth": 1280
            },
            headers=headers,
            timeout=15
        )
        if r.status_code != 200:
            continue
        data = r.json()
        for p in data.get("query", {}).get("pages", {}).values():
            info = p.get("imageinfo", [{}])[0]
            url = info.get("thumburl") or info.get("url")
            if not url or url in seen or info.get("width", 0) < 500:
                continue
            if any(ext in url.lower() for ext in [".svg", ".ogg", ".webm", "logo", "icon"]):
                continue
            seen.add(url)
            img_r = requests.get(url, headers=headers, timeout=15)
            if img_r.status_code != 200:
                continue
            img = Image.open(BytesIO(img_r.content)).convert("RGB")
            scale = max(1080 / img.width, 1920 / img.height)
            img = img.resize((int(img.width * scale), int(img.height * scale)), Image.Resampling.LANCZOS)
            left, top = (img.width - 1080) // 2, (img.height - 1920) // 2
            img = img.crop((left, top, left + 1080, top + 1920))
            img = img.point(lambda x: int(x * 0.72))
            fname = f"pics/img_{idx:02d}.jpg"
            img.save(fname, "JPEG", quality=92)
            img_files.append(fname)
            print(f"Berhasil unduh: {fname}")
            idx += 1
            if len(img_files) >= 12:
                break
    except Exception as e:
        print(f"Info {title}: {e}")
    if len(img_files) >= 12:
        break

if not img_files:
    raise RuntimeError("Tidak ada gambar yang berhasil diunduh.")

# 2. Cek durasi vo.wav
dur_out = subprocess.check_output([
    "ffprobe", "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", "vo.wav"
]).decode().strip()
total_dur = float(dur_out)
dur_per_img = total_dur / len(img_files)

# 3. Auto-subtitle Whisper + koreksi ejaan
model = whisper.load_model("base")
result = model.transcribe("vo.wav", language="id")

koreksi = {
    r"\bsepul\s*tura\b": "SEPULTURA",
    r"\bsao\s*paulo\b": "SÃO PAULO",
    r"\bsau\s*paulo\b": "SÃO PAULO",
    r"\bandreas\s*kiser\b": "ANDREAS KISSER",
    r"\bandreas\s*kisser\b": "ANDREAS KISSER"
}

def fmt_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int((sec - int(sec)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

with open("subs.srt", "w", encoding="utf-8") as f:
    for i, seg in enumerate(result["segments"], 1):
        txt = seg["text"].strip()
        for pat, rep in koreksi.items():
            txt = re.sub(pat, rep, txt, flags=re.IGNORECASE)
        f.write(f"{i}\n{fmt_time(seg['start'])} --> {fmt_time(seg['end'])}\n{txt.upper()}\n\n")

# 4. Render klip zoom halus & gabungkan pakai FFmpeg
klip_list = []
for i, img_path in enumerate(img_files):
    out_clip = f"pics/clip_{i:02d}.mp4"
    frames = int(dur_per_img * 30)
    zoom_expr = "min(zoom+0.0008,1.12)" if i % 2 == 0 else "if(eq(on,1),1.12,max(zoom-0.0008,1.0))"
    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", img_path,
        "-vf", f"zoompan=z='{zoom_expr}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30",
        "-t", str(dur_per_img), "-c:v", "libx264", "-pix_fmt", "yuv420p", out_clip
    ], check=True)
    klip_list.append(out_clip)

with open("concat.txt", "w") as f:
    for k in klip_list:
        f.write(f"file '{k}'\n")

subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
    "-i", "vo.wav",
    "-vf", "subtitles=subs.srt:force_style='FontName=DejaVu Sans,FontSize=18,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Alignment=2,MarginV=65'",
    "-c:v", "libx264", "-preset", "fast", "-c:a", "aac", "-b:a", "192k", "-shortest",
    "Sepultura_Shorts_Final.mp4"
], check=True)
