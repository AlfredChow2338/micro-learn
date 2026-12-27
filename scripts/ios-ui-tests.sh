#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IOS="$ROOT/ios"

if ! command -v xcodegen >/dev/null 2>&1; then
  echo "xcodegen is required. Install it with: brew install xcodegen" >&2
  exit 1
fi

if ! command -v xcodebuild >/dev/null 2>&1; then
  echo "xcodebuild is required. Run this script on macOS with Xcode 15+." >&2
  exit 1
fi

cd "$IOS"
xcodegen generate

DESTINATION="${IOS_TEST_DESTINATION:-}"
if [[ -z "$DESTINATION" ]]; then
  DEVICE_NAME="$(
    xcrun simctl list devices available |
      awk -F '[()]' '/iPhone/ && $0 !~ /unavailable/ { gsub(/^[[:space:]]+|[[:space:]]+$/, "", $1); print $1; exit }'
  )"
  if [[ -z "$DEVICE_NAME" ]]; then
    echo "No available iPhone simulator found." >&2
    exit 1
  fi
  DESTINATION="platform=iOS Simulator,name=${DEVICE_NAME}"
fi

echo "Running MicroLearn XCUITest suite on ${DESTINATION}"
xcodebuild test \
  -project MicroLearn.xcodeproj \
  -scheme MicroLearn \
  -destination "$DESTINATION" \
  -only-testing:MicroLearnUITests \
  CODE_SIGNING_ALLOWED=NO
