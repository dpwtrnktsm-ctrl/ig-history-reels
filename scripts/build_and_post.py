import os, json, glob, time, shutil, subprocess, textwrap, requests

TITLE_COLOR = "#FFD700"
TITLE_SIZE = 80
SUB_COLOR = "white"
SUB_SIZE = 66
BOX_OPACITY = 0.60
FADE_DURATION = 0.35
BGM_VOLUME = 0.22
MAX_CHARS_PER_LINE = 11

DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"

def format_jp_text(text, max_chars=MAX_CHARS_PER_LINE):
    lines = textwrap.wrap(text, width=max_chars)
    return "\n".join(lines).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")

queues = sorted(glob.glob("queue/*"))
if not queues:
    print("投稿待ちデータがありません")
    exit(0)

target_dir = queues[0]
print(f"処理対象フォルダ: {target_dir} (DRY_RUN={DRY_RUN})")

with open(f"{target_dir}/data.json", encoding="utf-8") as f:
    data = json.load(f)

clip_files = []
for s in data["scenes"]:
    idx = s["scene"]
    img = f"{target_dir}/scene{idx}.png"
    out_clip = f"/tmp/clip_{idx}.mp4"
    se_file = f"assets/se_{s['se']}.mp3"
    if not os.path.exists(se_file):
        print(f"警告: {se_file} が見つからないため assets/se_bottom1.mp3 を代用します")
        se_file = "assets/se_bottom1.mp3"

    sub_text = format_jp_text(s["subtitle"])

    base_vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        "zoompan=z='min(zoom+0.0015,1.15)':d=150:s=1080x1920,"
        f"drawbox=x=0:y=0:w='iw*(({idx}-1)*5+t)/25':h=14:color={TITLE_COLOR}@0.9:t=fill,"
    )

    if idx == 1:
        title_text = format_jp_text(data["title"], max_chars=10)
        vf_filter = base_vf + (
            f"drawtext=fontfile=assets/font.ttf:text='{title_text}':fontcolor={TITLE_COLOR}:fontsize={TITLE_SIZE}:"
            f"borderw=8:bordercolor=black:box=1:boxcolor=black@{BOX_OPACITY}:boxborderw=24:"
            "line_spacing=18:x=(w-text_w)/2:y=h*0.18,"
            f"drawtext=fontfile=assets/font.ttf:text='{sub_text}':fontcolor={SUB_COLOR}:fontsize={SUB_SIZE}:"
            f"borderw=6:bordercolor=black:box=1:boxcolor=black@{BOX_OPACITY}:boxborderw=20:"
            "line_spacing=16:x=(w-text_w)/2:y=h*0.72"
        )
    else:
        vf_filter = base_vf + (
            f"drawtext=fontfile=assets/font.ttf:text='{sub_text}':fontcolor={SUB_COLOR}:fontsize={SUB_SIZE}:"
            f"borderw=6:bordercolor=black:box=1:boxcolor=black@{BOX_OPACITY}:boxborderw=20:"
            "line_spacing=16:x=(w-text_w)/2:y=h*0.72"
        )

    cmd = [
        "ffmpeg", "-y", "-loop", "1", "-t", "5", "-i", img, "-i", se_file,
        "-vf", vf_filter,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-shortest", out_clip
    ]
    subprocess.run(cmd, check=True)
    clip_files.append(out_clip)

if FADE_DURATION > 0 and len(clip_files) == 5:
    inputs = []
    for c in clip_files:
        inputs.extend(["-i", c])
    d = FADE_DURATION
    filter_complex = (
        f"[0:v][1:v]xfade=transition=fade:duration={d}:offset={5-d}[v01];"
        f"[v01][2:v]xfade=transition=fade:duration={d}:offset={10-2*d}[v02];"
        f"[v02][3:v]xfade=transition=fade:duration={d}:offset={15-3*d}[v03];"
        f"[v03][4:v]xfade=transition=fade:duration={d}:offset={20-4*d}[vout];"
        f"[0:a][1:a]acrossfade=d={d}[a01];"
        f"[a01][2:a]acrossfade=d={d}[a02];"
        f"[a02][3:a]acrossfade=d={d}[a03];"
        f"[a03][4:a]acrossfade=d={d}[aout]"
    )
    subprocess.run(
        ["ffmpeg", "-y"] + inputs + [
            "-filter_complex", filter_complex,
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "/tmp/merged.mp4"
        ], check=True
    )
else:
    with open("/tmp/concat.txt", "w") as f:
        for c in clip_files:
            f.write(f"file '{c}'\n")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "/tmp/concat.txt", "-c", "copy", "/tmp/merged.mp4"], check=True)

subprocess.run([
    "ffmpeg", "-y", "-i", "/tmp/merged.mp4", "-stream_loop", "-1", "-i", "assets/bgm.mp3",
    "-filter_complex", f"[1:a]volume={BGM_VOLUME}[bgm];[0:a][bgm]amix=inputs=2:duration=first[a]",
    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "/tmp/final.mp4"
], check=True)

print("動画レンダリング完了: /tmp/final.mp4")

if DRY_RUN:
    print("DRY_RUNモードのためInstagram投稿をスキップしました。")
    exit(0)

IG_USER_ID = os.environ["IG_USER_ID"]
IG_ACCESS_TOKEN = os.environ["IG_ACCESS_TOKEN"]
GITHUB_TOKEN = os.environ["GITHUB_TOKEN"]
REPO = os.environ["GITHUB_REPOSITORY"]

rel_res = requests.post(
    f"https://github.com{REPO}/releases",
    headers={"Authorization": f"token {GITHUB_TOKEN}"},
    json={"tag_name": f"tmp-{int(time.time())}", "name": "temp-reel"}
).json()
upload_url = rel_res["upload_url"].split("{")[0] + "?name=reel.mp4"
with open("/tmp/final.mp4", "rb") as vf:
    asset_res = requests.post(
        upload_url,
        headers={"Authorization": f"token {GITHUB_TOKEN}", "Content-Type": "video/mp4"},
        data=vf.read()
    ).json()
video_public_url = asset_res["browser_download_url"]

container = requests.post(
    f"https://facebook.com{IG_USER_ID}/media",
    data={
        "media_type": "REELS",
        "video_url": video_public_url,
        "caption": data["caption"],
        "access_token": IG_ACCESS_TOKEN
    }
).json()
if "id" not in container:
    raise RuntimeError(f"Instagram Media作成エラー: {container}")
creation_id = container["id"]

for _ in range(18):
    status = requests.get(
        f"https://facebook.com{creation_id}",
        params={"fields": "status_code,status", "access_token": IG_ACCESS_TOKEN}
    ).json()
    if status.get("status_code") == "FINISHED":
        break
    if status.get("status_code") == "ERROR":
        raise RuntimeError(f"Instagram 動画処理エラー: {status}")
    time.sleep(10)

pub_res = requests.post(
    f"https://facebook.com{IG_USER_ID}/media_publish",
    data={"creation_id": creation_id, "access_token": IG_ACCESS_TOKEN}
).json()
if "id" not in pub_res:
    raise RuntimeError(f"Instagram 公開エラー: {pub_res}")

os.makedirs("published", exist_ok=True)
shutil.move(target_dir, f"published/{os.path.basename(target_dir)}")
requests.delete(f"https://github.com{REPO}/releases/{rel_res['id']}", headers={"Authorization": f"token {GITHUB_TOKEN}"})
print(f"投稿完了！ Media ID: {pub_res['id']}")
