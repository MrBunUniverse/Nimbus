#!/bin/sh
# Builds Nimbus.app here (menubar.swift): starts the server if needed, opens the web UI, shows renders in the menu bar.
# The app remembers this folder, so it still works if copied to /Applications. Rebuild if the folder moves.
set -e
cd "$(dirname "$0")"; here=$(pwd); py=$(command -v python3 || true); app=Nimbus.app
if ! "$py" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
	echo "Nimbus needs Python 3.12 or newer, found: $("$py" --version 2>&1 || echo none). Try: brew install python" >&2
	exit 1
fi
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

command -v swiftc >/dev/null || { echo "Nimbus needs Apple's command line tools. Run: xcode-select --install" >&2; exit 1; }
rm -rf "$app"; mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
swiftc -O menubar.swift -o "$app/Contents/MacOS/Nimbus"
cp web/logo.svg "$app/Contents/Resources/logo.svg"
plist="$app/Contents/Info.plist"
plutil -create xml1 "$plist"
for pair in CFBundleExecutable=Nimbus CFBundleIdentifier=local.nimbus.app CFBundleName=Nimbus CFBundlePackageType=APPL CFBundleIconFile=icon; do
	plutil -insert "${pair%%=*}" -string "${pair#*=}" "$plist"
done
plutil -insert NimbusPython -string "$py" "$plist"
plutil -insert NimbusFolder -string "$here" "$plist"

mkdir "$tmp/icon.iconset"
for s in 16 32 128 256 512; do
	sips -s format png -z $s $s web/logo.svg --out "$tmp/icon.iconset/icon_${s}x$s.png" >/dev/null
	sips -s format png -z $((s*2)) $((s*2)) web/logo.svg --out "$tmp/icon.iconset/icon_${s}x$s@2x.png" >/dev/null
done
iconutil -c icns "$tmp/icon.iconset" -o "$app/Contents/Resources/icon.icns"
codesign --force -s - "$app"
echo "Built $here/$app"
