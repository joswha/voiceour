#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
APP=${1:-"$ROOT/.build/Voiceour.app"}
BIN="$APP/Contents/MacOS/Voiceour"
SIDECAR="$APP/Contents/MacOS/voiceour-asr"
LICENSES="$APP/Contents/Resources/THIRD-PARTY-LICENSES.txt"

fail() {
  echo "verify_bundle.sh: $*" >&2
  exit 1
}

[ -x "$BIN" ] || fail "missing executable $BIN; run scripts/bundle.sh first"

# The whole point of the bundle: a copied .app must carry its own ASR sidecar.
[ -x "$SIDECAR" ] || fail "missing ASR sidecar $SIDECAR; run scripts/bundle.sh first"
voicecore_resources="$APP/Contents/Resources/voiceour_VoiceCore.bundle"
if [ -d "$voicecore_resources/Contents" ]; then
  voicecore_resources="$voicecore_resources/Contents/Resources"
fi
[ -s "$voicecore_resources/ordinary-words.txt" ] || fail "missing VoiceCore ordinary-word resource"
binary_archs=$(lipo -archs "$BIN")
[ "$binary_archs" = "arm64" ] || fail "unexpected architectures for $BIN: $binary_archs"
sidecar_archs=$(lipo -archs "$SIDECAR")
[ "$sidecar_archs" = "arm64" ] || fail "unexpected architectures for $SIDECAR: $sidecar_archs"
codesign --verify --strict --verbose=2 "$SIDECAR"

# MIT obliges ggml, transcribe.cpp and llama.cpp notices to travel with each binary,
# Apache-2.0 the Granite weights' attribution, and a downloader of the .app alone never sees
# the source tree. The literal strings are the assertions that matter: existence and size
# cannot tell a real licence body from a heading whose generation silently produced nothing.
[ -f "$LICENSES" ] || fail "missing $LICENSES; run scripts/bundle.sh first"
[ -s "$LICENSES" ] || fail "empty $LICENSES"
# ggml and llama.cpp credit the same authors. Check them in their own sections.
sed -n '/^ggml -- MIT$/,/^transcribe.cpp Granite port -- MIT$/p' "$LICENSES" | grep -Fq 'The ggml authors' ||
  fail "$LICENSES does not carry the ggml copyright notice"
grep -Fq 'The transcribe.cpp authors' "$LICENSES" ||
  fail "$LICENSES does not carry the transcribe.cpp copyright notice"
llama_notice=$(sed -n '/^llama\.cpp Qwen3 port -- MIT$/,/^Granite speech model weights -- Apache-2.0$/p' "$LICENSES")
printf '%s\n' "$llama_notice" | grep -Fq 'The ggml authors' ||
  fail "$LICENSES does not carry the llama.cpp copyright notice"
printf '%s\n' "$llama_notice" | grep -Eq '^[0-9a-f]{40} onto the ggml above' ||
  fail "$LICENSES does not carry the llama.cpp pin"
grep -Fq 'Model:        IBM Granite Speech 5.0 470M TurboCTC' "$LICENSES" ||
  fail "$LICENSES does not carry the Granite model attribution"

plutil -lint "$ROOT/Resources/Info.plist" "$ROOT/Resources/Voiceour.entitlements"

bundle_id=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$APP/Contents/Info.plist")
[ "$bundle_id" = "com.voiceour.app" ] || fail "unexpected CFBundleIdentifier: $bundle_id"

lsui_element=$(/usr/libexec/PlistBuddy -c 'Print LSUIElement' "$APP/Contents/Info.plist")
[ "$lsui_element" = "true" ] || fail "unexpected LSUIElement: $lsui_element"

microphone_usage=$(/usr/libexec/PlistBuddy -c 'Print NSMicrophoneUsageDescription' "$APP/Contents/Info.plist")
[ -n "$microphone_usage" ] || fail "NSMicrophoneUsageDescription is empty"

min_os=$(/usr/libexec/PlistBuddy -c 'Print LSMinimumSystemVersion' "$APP/Contents/Info.plist")
[ "$min_os" = "27.0" ] || fail "unexpected LSMinimumSystemVersion: $min_os"
for binary in "$BIN" "$SIDECAR"; do
  build=$(xcrun vtool -show-build "$binary")
  printf '%s\n' "$build"
  printf '%s\n' "$build" | grep -Eq '^ *minos 27\.' || fail "$binary is not built for macOS 27: $build"
  printf '%s\n' "$build" | grep -Eq '^ *sdk 27\.' || fail "$binary was not linked against the macOS 27 SDK: $build"
done

codesign --display --verbose=4 "$APP"
entitlements=$(codesign --display --entitlements - --xml "$APP" 2>&1)
printf '%s\n' "$entitlements"

case "$entitlements" in
  *com.apple.security.device.audio-input*) ;;
  *) fail "missing audio-input entitlement" ;;
esac
case "$entitlements" in
  *com.apple.security.app-sandbox*) fail "unexpected app sandbox entitlement" ;;
esac
case "$entitlements" in
  *com.apple.security.device.input-monitoring*) fail "unexpected input-monitoring entitlement" ;;
esac

codesign --verify --deep --strict --verbose=2 "$APP"

# Apple's own pre-distribution linter, reported and never enforced here. An ad-hoc or
# locally signed bundle is the correct artifact for `make bundle`, and it always has a
# fatal "Notary Ticket Missing" finding, so failing on it would break verification for
# every contributor. scripts/sign_notarize.sh runs the same tool as a hard gate after
# stapling, which is the only path that claims to be distributable. Absent before the
# macOS releases that ship it, hence the guard.
if [ -x /usr/bin/syspolicy_check ]; then
  printf '%s\n' "syspolicy_check distribution findings (informational):"
  /usr/bin/syspolicy_check distribution "$APP" 2>&1 | sed 's/^/  /' || true
else
  printf '%s\n' "syspolicy_check is unavailable on this host; skipping distribution findings"
fi

printf '%s\n' "Voiceour bundle verification passed"
