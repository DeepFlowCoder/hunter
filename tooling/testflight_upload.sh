#!/usr/bin/env bash
# tooling/testflight_upload.sh — builds Hunter's iPhone app, signs it in Apple's cloud, uploads it to TestFlight and puts
# the build in the internal group. Run by the release (job testflight of version.yml) and by testflight-rebuild.yml
# on a macOS runner, never by hand; the API key reaches it only through the environment of those jobs.
#
#   bash tooling/testflight_upload.sh <version> [renew]
#
# Environment: HUNTER_ASC_KEY (the .p8's text), HUNTER_ASC_KEY_ID, HUNTER_ASC_ISSUER_ID, HUNTER_ASC_TEAM_ID.
# With `renew` the build is the version's code again with a higher build number, and only when the newest build is
# 75 days old (TestFlight drops a build after 90).
set -euo pipefail

VERSION="${1:-}"
MODE="${2:-}"
[ -n "$VERSION" ] || { echo "usage: bash tooling/testflight_upload.sh <version> [renew]" >&2; exit 2; }
for N in HUNTER_ASC_KEY HUNTER_ASC_KEY_ID HUNTER_ASC_ISSUER_ID HUNTER_ASC_TEAM_ID; do
  [ -n "${!N:-}" ] || { echo "$N is not set" >&2; exit 1; }
done

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
(umask 077; printf '%s' "$HUNTER_ASC_KEY" > "$WORK/AuthKey.p8")
export HUNTER_ASC_KEY_FILE="$WORK/AuthKey.p8"
unset HUNTER_ASC_KEY

RENEW=()
[ "$MODE" != renew ] || RENEW=(--renew-after)
python3 -E -S tooling/testflight.py plan --version "$VERSION" ${RENEW[@]+"${RENEW[@]}"} > "$WORK/plan"
BUILD="$(sed -n 's/^build=//p' "$WORK/plan")"
sed -n 's/^reason=/plan: /p' "$WORK/plan"
if [ -z "$BUILD" ]; then
  echo "No new build is due yet."
  exit 0
fi
echo "Version $VERSION, build $BUILD"

bash ios/xcodegen/generate.sh "$WORK"

AUTH=(-allowProvisioningUpdates -authenticationKeyPath "$HUNTER_ASC_KEY_FILE"
      -authenticationKeyID "$HUNTER_ASC_KEY_ID" -authenticationKeyIssuerID "$HUNTER_ASC_ISSUER_ID")

# xcodebuild prints the name of a refused signing step but never the key; the log is kept only to name the role.
refused() {
  if grep -q "Cloud signing permission error" "$1"; then
    echo "Apple refused cloud signing: the API key needs the Admin role in App Store Connect (App Manager cannot use cloud-managed distribution certificates)." >&2
  fi
  tail -n 30 "$1" >&2
  exit 1
}

xcodebuild archive -project ios/Hunter.xcodeproj -scheme Hunter -configuration Release \
  -destination "generic/platform=iOS" -archivePath "$WORK/Hunter.xcarchive" "${AUTH[@]}" \
  DEVELOPMENT_TEAM="$HUNTER_ASC_TEAM_ID" CODE_SIGN_STYLE=Automatic \
  MARKETING_VERSION="$VERSION" CURRENT_PROJECT_VERSION="$BUILD" > "$WORK/archive.log" 2>&1 || refused "$WORK/archive.log"

# The archive is what the export uploads: a bundle in it that kept the debug build's http exception stops the upload here.
python3 -E -S tooling/testflight.py bundle "$WORK/Hunter.xcarchive/Products/Applications/Hunter.app"

cat > "$WORK/export.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>method</key><string>app-store-connect</string>
  <key>destination</key><string>upload</string>
  <key>teamID</key><string>$HUNTER_ASC_TEAM_ID</string>
  <key>signingStyle</key><string>automatic</string>
  <key>manageAppVersionAndBuildNumber</key><false/>
</dict></plist>
PLIST
xcodebuild -exportArchive -archivePath "$WORK/Hunter.xcarchive" -exportOptionsPlist "$WORK/export.plist" \
  -exportPath "$WORK/export" "${AUTH[@]}" > "$WORK/export.log" 2>&1 || refused "$WORK/export.log"
echo "Upload to TestFlight finished; waiting for Apple to process it."

python3 -E -S tooling/testflight.py finish --version "$VERSION" --build "$BUILD"
