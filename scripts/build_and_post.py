import os, json, glob, time, shutil, subprocess, textwrap, requests

TITLE_COLOR = "#FFD700"
TITLE_SIZE = 82
SUB_COLOR = "white"
SUB_SIZE = 68
BOX_OPACITY = 0.65
FADE_DURATION = 0.30
BGM_VOLUME = 0.22
MAX_CHARS = 11
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"

def fmt(text, n=MAX_CHARS):
    lines = textwrap.wrap(text, width=n)
    return "\n".join(lines).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")

queues = sorted(glob.glob("queue/*"))
if not queues:
    print("投稿待ちデータがありません")
    exit(0)

target_dir = queues[0]
with open(f"{target_dir}/data.json", encoding="utf-8") as f:
    data = json.load(f)

MOTIONS = [
    "zoompan=z='min(zoom+0.003,1.28)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=150:s=1080x1920",
    "zoompan=z=1.18:x='(iw-iw/zoom)*(on/150)':y='ih/2-(ih/zoom/2)':d=150:s=1080x1920",
    "zoompan=z='max(1.28-0.003*on,1.02)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=150:s=1080x1920",
    "zoompan=z=1.18:x='(iw-iw/zoom)*(1-on/150)':y='ih/2-(ih/zoom/2)':d=150:s=1080x1920",
    "zoompan=z='min(zoom+0.003,1.28)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=150:s=1080x1920",
]

clips = []
for s in data["scenes"]:
    idx = s["scene"]
    img = f"{target_dir}/scene{idx}.png"
    out = f"/tmp/clip_{idx}.mp4"
    se = f"assets/se_{s['se']}.mp3"
    if not os.path.exists(se):
        se = "assets/se_bottom1.mp3"

    sub = fmt(s["subtitle"])
    mot = MOTIONS[(idx - 1) % 5]
    y_anim = "if(lt(t,0.25), h*0.76-(h*0.04)*(t/0.25), h*0.72)"
    alpha = "if(lt(t,0.2), t/0.2, 1)"
    shake = "crop=1080:1920:x='if(lt(t,0.25),18*sin(t*70),0)':y='if(lt(t,0.25),18*cos(t*60),0)'"

    vf = (
        f"scale=1120:1960:force_original_aspect_ratio=increase,crop=1120:1960,{shake},{mot},"
        f"drawbox=x=0:y=0:w='iw*(({idx}-1)*5+t)/25':h=14:color={TITLE_COLOR}@0.9:t=fill,"
    )
    if idx == 1:
        ttl = fmt(data["title"], 10)
        ty = "if(lt(t,0.25), h*0.14+(h*0.04)*(t/0.25), h*0.18)"
        vf += (
            f"drawtext=fontfile=assets/font.ttf:text='{ttl}':fontcolor={TITLE_COLOR}:fontsize={TITLE_SIZE}:"
            f"alpha='{alpha}':borderw=8:bordercolor=black:box=1:boxcolor=black@{BOX_OPACITY}:boxborderw=24:"
            f"line_spacing=18:x=(w-text_w)/2:y='{ty}',"
        )
    vf += (
        f"drawtext=fontfile=assets/font.ttf:text='{sub}':fontcolor={SUB_COLOR}:fontsize={SUB_SIZE}:"
        f"alpha='{alpha}':borderw=6:bordercolor=black:box=1:boxcolor=black@{BOX_OPACITY}:boxborderw=20:"
        f"line_spacing=16:x=(w-text_w)/2:y='{y_anim}'"
    )

    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-t", "5", "-i", img, "-i", se,
        "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-shortest", out
    ], check=True)
    clips.append(out)

ins = []
for c in clips:
    ins.extend(["-i", c])
d = FADE_DURATION
fc = (
    f"[0:v][1:v]xfade=transition=slideleft:duration={d}:offset={5-d}[v01];"
    f"[v01][2:v]xfade=transition=slideleft:duration={d}:offset={10-2*d}[v02];"
    f"[v02][3:v]xfade=transition=slideleft:duration={d}:offset={15-3*d}[v03];"
    f"[v03][4:v]xfade=transition=slideleft:duration={d}:offset={20-4*d}[vout];"
    f"[0:a][1:a]acrossfade=d={d}[a01];"
    f"[a01][2:a]acrossfade=d={d}[a02];"
    f"[a02][3:a]acrossfade=d={d}[a03];"
    f"[a03][4:a]acrossfade=d={d}[aout]"
)
subprocess.run([
    "ffmpeg", "-y", *ins, "-filter_complex", fc,
    "-map", "[vout]", "-map", "[aout]",
    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "/tmp/merged.mp4"
], check=True)

subprocess.run([
    "ffmpeg", "-y", "-i", "/tmp/merged.mp4", "-stream_loop", "-1", "-i", "assets/bgm.mp3",
    "-filter_complex", f"[1:a]volume={BGM_VOLUME}[bgm];[0:a][bgm]amix=inputs=2:duration=first[a]",
    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "/tmp/final.mp4"
], check=True)

if DRY_RUN:
    print("DRY_RUN完了: /tmp/final.mp4")
    exit(0)

IG_USER_ID = os.environ["IG_USER_ID"]
IG_ACCESS_TOKEN = os.environ["IG_ACCESS_TOKEN"]
GITHUB_TOKEN = os.environ["GITHUB_TOKEN"]
REPO = os.environ["GITHUB_REPOSITORY"]

rel = requests.post(
    f"https://github.com{REPO}/releases",
    headers={"Authorization": f"token {GITHUB_TOKEN}"},
    json={"tag_name": f"tmp-{int(time.time())}", "name": "temp-reel"}
).json()
up_url = rel["upload_url"].split("{")[0] + "?name=reel.mp4"
with open("/tmp/final.mp4", "rb") as vf:
    asset = requests.post(
        up_url,
        headers={"Authorization": f"token {GITHUB_TOKEN}", "Content-Type": "video/mp4"},
        data=vf.read()
    ).json()

cont = requests.post(
    f"https://facebook.com{IG_USER_ID}/media",
    data={"media_type": "REELS", "video_url": asset["browser_download_url"], "caption": data["caption"], "access_token": IG_ACCESS_TOKEN}
).json()
cid = cont["id"]

for _ in range(18):
    st = requests.get(f"https://facebook.com{cid}", params={"fields": "status_code", "access_token": IG_ACCESS_TOKEN}).json()
    if st.get("status_code") == "FINISHED":
        break
    time.sleep(10)

requests.post(f"https://facebook.com{IG_USER_ID}/media_publish", data={"creation_id": cid, "access_token": IG_ACCESS_TOKEN})
os.makedirs("published", exist_ok=True)
shutil.move(target_dir, f"published/{os.path.basename(target_dir)}")
requests.delete(f"https://github.com{REPO}/releases/{rel['id']}", headers={"Authorization": f"token {GITHUB_TOKEN}"})
EOF
