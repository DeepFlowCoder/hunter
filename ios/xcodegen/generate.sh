#!/usr/bin/env bash
# Generates ios/Hunter.xcodeproj with XcodeGen at the version and sha256 kept in ios/xcodegen/SHA256SUMS: brew would
# install whatever its formula holds that day. XcodeGen runs by its own path, so no xcodegen the runner image carries on
# PATH can stand in for it. Used by ios.yml and tooling/testflight_upload.sh, so one copy is tested.
#
#   bash ios/xcodegen/generate.sh <scratch folder>
set -euo pipefail

SCRATCH="${1:?usage: bash ios/xcodegen/generate.sh <scratch folder>}"
read -r SUM ZIP < ios/xcodegen/SHA256SUMS
VERSION="${ZIP#xcodegen-}"; VERSION="${VERSION%.zip}"
curl -fsSL --retry 3 -o "$SCRATCH/$ZIP" "https://github.com/yonaskolb/XcodeGen/releases/download/$VERSION/xcodegen.zip"
echo "$SUM  $SCRATCH/$ZIP" | shasum -a 256 -c -
unzip -q "$SCRATCH/$ZIP" -d "$SCRATCH"
"$SCRATCH/xcodegen/bin/xcodegen" --version
cd ios && "$SCRATCH/xcodegen/bin/xcodegen" generate
