#!/bin/sh
# Builds Nimbus.app here: double-click to start the server (if it is not running) and open the web UI.
# The app remembers this folder, so it still works if copied to /Applications. Rebuild if the folder moves.
set -e
cd "$(dirname "$0")"; here=$(pwd); py=$(command -v python3 || true); app=Nimbus.app
if ! "$py" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
	echo "Nimbus needs Python 3.12 or newer, found: $("$py" --version 2>&1 || echo none). Try: brew install python" >&2
	exit 1
fi
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

cat > "$tmp/main.applescript" <<AS
set ping to "curl -fs -m 2 -o /dev/null http://127.0.0.1:8420/"
try
	do shell script ping
on error
	-- launchd keeps it running; kickstart covers a job that is loaded but stopped
	do shell script "launchctl submit -l local.renderfarm.web -o /tmp/renderfarm-web.log -e /tmp/renderfarm-web.err -- " & quoted form of "$py" & " " & quoted form of "$here/run.py" & " || launchctl kickstart gui/\$(id -u)/local.renderfarm.web"
	try
		do shell script "for i in \$(seq 50); do " & ping & " && exit 0; sleep 0.2; done; exit 1"
	on error
		display alert "Nimbus did not start" message "See /tmp/renderfarm-web.err"
		return
	end try
end try
open location "http://127.0.0.1:8420"
AS
rm -rf "$app"; osacompile -o "$app" "$tmp/main.applescript"

mkdir "$tmp/icon.iconset"
for s in 16 32 128 256 512; do
	sips -s format png -z $s $s web/logo.svg --out "$tmp/icon.iconset/icon_${s}x$s.png" >/dev/null
	sips -s format png -z $((s*2)) $((s*2)) web/logo.svg --out "$tmp/icon.iconset/icon_${s}x$s@2x.png" >/dev/null
done
iconutil -c icns "$tmp/icon.iconset" -o "$app/Contents/Resources/applet.icns"
# newer osacompile ships an asset catalog that wins over applet.icns
rm -f "$app/Contents/Resources/Assets.car"
plutil -remove CFBundleIconName "$app/Contents/Info.plist" 2>/dev/null || true
codesign --force -s - "$app"
echo "Built $here/$app"
