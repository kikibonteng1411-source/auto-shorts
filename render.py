import os
import subprocess
from PIL import Image, ImageFilter

# 1. Ambil semua foto yang di-upload ke folder images/
valid_ext = (".jpg", ".jpeg", ".png", ".webp")
raw_imgs = sorted([
    os.path.join("images", f)
    for f in os.listdir("images")
    if f.lower().endswith(valid_ext)
])

if not raw_imgs:
    raise RuntimeError("Folder images/ masih kosong! Upload foto terlebih dahulu.")

os.makedirs("processed", exist_ok=True)
proc_imgs = []

# Proses tiap foto: background blur 9:16 + foto utama utuh di tengah atas
for idx, path in enumerate(raw_imgs, 1):
    img = Image.open(path).convert("RGB")
    
    bg_scale = max(1080 / img.width, 1920 / img.height)
    bg = img.resize((int(img.width * bg_scale), int(img.height * bg_scale)), Image.Resampling.LANCZOS)
    left, top = (bg.width - 1080) // 2, (bg.height - 1920) // 2
    bg = bg.crop((left, top, left + 1080, top + 1920)).filter(ImageFilter.GaussianBlur(25))
    bg = bg.point(lambda x: int(x * 0.45))
    
    fg_scale = 1080 / img.width
    fg_w = 1080
    fg_h = int(img.height * fg_scale)
    if fg_h > 1350:
        fg_scale = 1350 / img.height
        fg_h = 1350
        fg_w = int(img.width * fg_scale)
        
    fg = img.resize((fg_w, fg_h), Image.Resampling.LANCZOS)
    pos_x = (1080 - fg_w) // 2
    pos_y = (1450 - fg_h) // 2
    bg.paste(fg, (pos_x, pos_y))
    
    out_p = f"processed/img_{idx:02d}.jpg"
    bg.save(out_p, "JPEG", quality=92)
    proc_imgs.append(out_p)

# 2. Cek durasi vo.wav
dur_out = subprocess.check_output([
    "ffprobe", "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", "vo.wav"
]).decode().strip()
total_dur = float(dur_out)

# Ulangi urutan foto jika durasi audio lebih panjang agar berganti tiap ~2.5 detik
target_clips = max(len(proc_imgs), int(total_dur // 2.5))
looped_imgs = [proc_imgs[i % len(proc_imgs)] for i in range(target_clips)]
dur_per_clip = total_dur / len(looped_imgs)

# 3. Buat subtitle .srt dari naskah.txt
with open("naskah.txt", "r", encoding="utf-8") as f:
    lines = [line.strip() for line in f if line.strip()]

total_chars = sum(len(l) for l in lines)

def fmt_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int((sec - int(sec)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

cur_t = 0.0
with open("subs.srt", "w", encoding="utf-8") as f:
    for i, line in enumerate(lines, 1):
        seg_dur = (len(line) / total_chars) * total_dur
        end_t = min(total_dur, cur_t + seg_dur)
        f.write(f"{i}\n{fmt_time(cur_t)} --> {fmt_time(end_t)}\n{line.upper()}\n\n")
        cur_t = end_t

# 4. Render klip dengan gerak zoom halus & transisi fade-in
klip_list = []
for i, img_path in enumerate(looped_imgs):
    out_clip = f"processed/clip_{i:02d}.mp4"
    frames = int(dur_per_clip * 30)
    if i % 2 == 0:
        vf = f"scale=1200:-1,crop=1080:1920:'(iw-1080)/2':'(ih-1920)/2',zoompan=z='1+0.06*on/{frames}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30,fade=t=in:st=0:d=0.25"
    else:
        vf = f"scale=1200:-1,crop=1080:1920:'(iw-1080)/2':'(ih-1920)/2',zoompan=z='1.06-0.06*on/{frames}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30,fade=t=in:st=0:d=0.25"
        
    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", img_path,
        "-vf", vf,
        "-t", str(dur_per_clip), "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", out_clip
    ], check=True)
    klip_list.append(out_clip)

with open("concat.txt", "w") as f:
    for k in klip_list:
        f.write(f"file '{k}'\n")

# 5. Gabungkan klip + vo.wav + subtitle kecil rapi di area bawah
subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
    "-i", "vo.wav",
    "-vf", "subtitles=subs.srt:force_style='FontName=DejaVu Sans,FontSize=13,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H80000000,BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=140'",
    "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k", "-shortest",
    "Sepultura_Shorts_Final.mp4"
], check=True)
