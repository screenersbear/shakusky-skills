#!/bin/bash
# Installs or updates Cull Assist. Safe to run again: it never touches your settings file or photos.
#
#   ~/Library/Application Support/Cull Assist   the program, its own Python, ExifTool and face models
#   ~/Library/Scripts/Capture One Scripts       "Cull Assist" and "Cull Assist – Sample"
#   ~/Pictures/Cull Assist/settings.toml       your thresholds (made once, then yours to edit)
#   ~/Pictures/Cull Assist/Reports             one folder per check
#
# Nothing needs an admin password. To remove it all, delete those folders.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SUP="$HOME/Library/Application Support/Cull Assist"
SCRIPTS="$HOME/Library/Scripts/Capture One Scripts"
EXIFTOOL_VERSION="13.63"
EXIFTOOL_SHA256="c6438851b971886f2eb35426ea5bc8960f34ae4eddeca3198a57af5b0ad49cbd"
LANDMARKER_SHA256="64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
YUNET_SHA256="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
export UV_PYTHON_INSTALL_DIR="$SUP/tools/python" UV_CACHE_DIR="$HOME/Library/Caches/Cull Assist/uv"
mkdir -p "$SUP/tools" "$SUP/models" "$SCRIPTS"

fetch() {  # url, file, sha256
  [ -f "$2" ] && echo "$3  $2" | shasum -a 256 -c - >/dev/null 2>&1 && return 0
  echo "Downloading $(basename "$2")"
  curl -fsSL -o "$2" "$1"
  echo "$3  $2" | shasum -a 256 -c - >/dev/null || { rm -f "$2"; echo "Checksum failed for $2"; exit 1; }
}

# 1. ExifTool (pure Perl; runs on the Mac's built-in Perl)
if [ ! -x "$SUP/tools/exiftool/exiftool" ]; then
  TARBALL="$SUP/tools/Image-ExifTool-$EXIFTOOL_VERSION.tar.gz"
  fetch "https://sourceforge.net/projects/exiftool/files/Image-ExifTool-$EXIFTOOL_VERSION.tar.gz/download" "$TARBALL" "$EXIFTOOL_SHA256"
  tar xzf "$TARBALL" -C "$SUP/tools" && rm "$TARBALL"
  mv "$SUP/tools/Image-ExifTool-$EXIFTOOL_VERSION" "$SUP/tools/exiftool"
fi

# 2. Python 3.12 and the packages, in a private environment (uv comes from PyPI)
UV="$SUP/tools/uvpkg/bin/uv"
[ -x "$UV" ] || /usr/bin/python3 -m pip install --quiet --disable-pip-version-check --target "$SUP/tools/uvpkg" uv
if [ ! -x "$SUP/venv/bin/python" ]; then
  "$UV" python install 3.12 --no-bin
  "$UV" venv --python 3.12 --python-preference only-managed "$SUP/venv"
fi
VIRTUAL_ENV="$SUP/venv" "$UV" pip install --quiet -r "$HERE/requirements.txt"

# 3. Face models: OpenCV's YuNet face finder and Google's MediaPipe face landmarker
fetch "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx" \
  "$SUP/models/face_detection_yunet_2023mar.onnx" "$YUNET_SHA256"
fetch "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task" \
  "$SUP/models/face_landmarker.task" "$LANDMARKER_SHA256"

# 4. The program itself (copied, so Capture One never has to reach into OneDrive)
mkdir -p "$SUP/app"
rsync -a --delete --exclude "__pycache__" "$HERE/cull_assist.py" "$HERE/report_card.py" "$HERE/cullassist" \
  "$HERE/../shared/brain_inbox.py" "$SUP/app/"

# 5. The Capture One Scripts menu items
build_script() {  # sample mode true/false, output name
  local source="$HOME/Library/Caches/Cull Assist/launcher-$1.applescript"
  mkdir -p "$(dirname "$source")"
  sed "s/«SAMPLE_MODE»/$1/" "$HERE/capture_one/launcher.applescript" > "$source"
  osacompile -o "$SCRIPTS/$2" "$source"
}
build_script false "Cull Assist.scpt"
build_script true "Cull Assist – Sample.scpt"

# 6. Your settings file, made once
"$SUP/venv/bin/python" -c "import sys; sys.path.insert(0, '$SUP/app'); from cullassist import settings; print('Settings:', settings.ensure_user_settings())"

echo "Installed. In Capture One: Scripts > Cull Assist, or Scripts > Cull Assist – Sample."
