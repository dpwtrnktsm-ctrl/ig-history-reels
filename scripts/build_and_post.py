import os, json, glob, time, shutil, subprocess, urllib.parse, requests

FADE_DURATION = 0.30
BGM_VOLUME = 0.22
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"

queues = sorted(glob.glob("queue/*"))
if not queues:
    print("投稿待ちデータがありません")
    exit(0)

target_dir = queues[0]
print(f"処理対象フォルダ: {target_dir} (DRY_RUN={DRY_RUN})")

with open(f"{target_dir}/data.json", encoding="utf-8") as f:
    data = json.load(f)

html_path = os.path.abspath("scripts/scene3d.html")
clip_files = []
DEFAULT_ACTIONS = ["celebrate", "walk", "shock", "work", "celebrate"]

for s in data["scenes"]:
    idx = s["scene"]
    raw_vid = f"/tmp/raw3d_{idx}.mp4"
    out_clip = f"/tmp/clip_{idx}.mp4"
    se_file = f"assets/se_{s['se']}.mp3"
    if not os.path.exists(se_file):
        se_file = "assets/se_bottom1.mp3"

    q = urllib.parse.urlencode({
        "scene": idx,
        "title": data["title"],
        "sub": s["subtitle"],
        "theme": s.get("theme", "rome"),
        "action": s.get("action", DEFAULT_ACTIONS[(idx - 1) % 5])
    })
    url = f"file://{html_path}?{q}"

    # 3D描画が確実に完了するようウィンドウサイズ指定＆SwiftShader有効化
    chrome_proc = subprocess.Popen([
        "google-chrome", "--no-sandbox", "--disable-dev-shm-usage",
        "--no-first-run", "--no-default-browser-check",
        f"--user-data-dir=/tmp/chrome_prof_{idx}",
        "--enable-webgl", "--ignore-gpu-blocklist",
        "--window-size=1080,1920", "--window-position=0,0", "--app=" + url
    ], env={**os.environ, "DISPLAY": ":99"})

    # ページとThree.jsの初回描画が完了するまで3.5秒しっかり待機
    time.sleep(3.5)

    subprocess.run([
        "ffmpeg", "-y", "-f", "x11grab", "-video_size", "1080x1920",
        "-framerate", "24", "-i", ":99", "-t", "5",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", raw_vid
    ], check=True)

    chrome_proc.terminate()
    chrome_proc.wait()

    subprocess.run([
        "ffmpeg", "-y", "-i", raw_vid, "-i", se_file,
        "-c:v", "copy", "-c:a", "aac", "-shortest", out_clip
    ], check=True)
    clip_files.append(out_clip)

inputs = []
for c in clip_files:
    inputs.extend(["-i", c])
d = FADE_DURATION
filter_complex = (
    f"[0:v][1:v]xfade=transition=slideleft:duration={d}:offset={5-d}[v01];"
    f"[v01][2:v]xfade=transition=slideleft:duration={d}:offset={10-2*d}[v02];"
    f"[v02][3:v]xfade=transition=slideleft:duration={d}:offset={15-3*d}[v03];"
    f"[v03][4:v]xfade=transition=slideleft:duration={d}:offset={20-4*d}[vout];"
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

subprocess.run([
    "ffmpeg", "-y", "-i", "/tmp/merged.mp4", "-stream_loop", "-1", "-i", "assets/bgm.mp3",
    "-filter_complex", f"[1:a]volume={BGM_VOLUME}[bgm];[0:a][bgm]amix=inputs=2:duration=first[a]",
    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "/tmp/final.mp4"
], check=True)

print("3Dブロック動画レンダリング完了: /tmp/final.mp4")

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
