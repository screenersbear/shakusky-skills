#!/bin/bash
# Builds "dist/Cut Bad Footage (Windows).zip" on this Mac: the Go checker cross-compiled for
# Windows, the Windows FFmpeg (LGPL) build, the Resolve script, an installer and a READ ME.
# Needs the Go toolchain and the FFmpeg download unpacked in $build (see below).
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
build="${DEAD_FOOTAGE_BUILD:-$HOME/Library/Caches/Dead Footage Build}"
ffmpeg_dir="$(ls -d "$build"/ffmpeg-win/ffmpeg-*-win64-lgpl-* | head -1)"
dist="$here/dist"
stage="$dist/.stage-win/Cut Bad Footage (Windows)"

rm -rf "$dist/.stage-win"
mkdir -p "$stage/files"
(cd "$here/windows" && GOOS=windows GOARCH=amd64 GOTOOLCHAIN=local \
    GOPATH="$build/gopath" GOCACHE="$build/gocache" \
    "$build/go/bin/go" build -trimpath -ldflags "-H=windowsgui -s -w" -o "$stage/files/deadfootage.exe" .)
cp "$ffmpeg_dir/bin/ffmpeg.exe" "$stage/files/"
cp "$here/Cut Bad Footage from Timeline.lua" "$here/settings.txt" "$stage/files/"
# Windows text files get Windows line endings (the installer needs them; Notepad prefers them).
crlf() { perl -pe 's/\r?\n/\r\n/' "$1" > "$2"; }
crlf "$here/share/windows/Install Cut Bad Footage.bat" "$stage/Install Cut Bad Footage.bat"
crlf "$here/share/windows/READ ME.txt" "$stage/READ ME.txt"
crlf "$ffmpeg_dir/LICENSE.txt" "$stage/FFmpeg LICENSE.txt"

rm -f "$dist/Cut Bad Footage (Windows).zip"
ditto -c -k --norsrc --noextattr --keepParent "$stage" "$dist/Cut Bad Footage (Windows).zip"
rm -rf "$dist/.stage-win"
echo "Made $dist/Cut Bad Footage (Windows).zip"
