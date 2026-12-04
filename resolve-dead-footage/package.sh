#!/bin/bash
# Builds "dist/Cut Bad Footage.zip": a copy to send to someone else. It carries a ready-built
# helper for both Apple Silicon and Intel Macs, so they don't need Xcode tools to install it.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dist="$here/dist"
stage="$dist/.stage/Cut Bad Footage"

rm -rf "$dist/.stage"
mkdir -p "$stage/files"
for arch in arm64 x86_64; do
    swiftc -O -swift-version 5 -target "$arch-apple-macos12" "$here/analyzer/"*.swift \
        -o "$dist/.stage/deadfootage-$arch"
done
lipo -create "$dist/.stage/deadfootage-arm64" "$dist/.stage/deadfootage-x86_64" -output "$stage/files/deadfootage"
codesign --force --sign - "$stage/files/deadfootage"
cp "$here/Cut Bad Footage from Timeline.lua" "$here/Make Vertical Timeline.lua" "$here/Make Highlight Reel.lua" \
    "$here/Cut Dead Air from Timeline.lua" "$here/settings.txt" "$stage/files/"
cp "$here/share/Install Cut Bad Footage.command" "$here/share/READ ME.txt" "$stage/"
chmod +x "$stage/Install Cut Bad Footage.command"

rm -f "$dist/Cut Bad Footage.zip"
ditto -c -k --norsrc --noextattr --keepParent "$stage" "$dist/Cut Bad Footage.zip"
rm -rf "$dist/.stage"
echo "Made $dist/Cut Bad Footage.zip"
