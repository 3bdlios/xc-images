#!/bin/sh
# XC OpenATV Obsidian poster repair: install the packaged fix and select the infobar.
set -eu
[ "$(id -u)" = 0 ] || { echo 'Run this command as root.'; exit 1; }
[ -f /usr/lib/enigma2/python/Plugins/Extensions/ObsidianPosters/plugin.py ] || { echo 'Install Obsidian Posters from Obsidian Apps first.'; exit 1; }
command -v opkg >/dev/null
work=$(mktemp -d /tmp/xc-poster-fix.XXXXXX)
trap 'rm -rf "$work"' EXIT HUP INT TERM
base=https://raw.githubusercontent.com/3bdlios/xc-images/main
wget -qO "$work/fix.ipk" "$base/feed/all/enigma2-plugin-extensions-obsidian-posters_1.1.0-r1.xc1_all.ipk"
echo '4cedc94816748e386727944e9ea2ac7ad516735ce94bda1bff6ce67bb92cd062  '"$work/fix.ipk" | sha256sum -c -
wget -qO "$work/setup.py" "$base/sources/openatv/obsidian-posters/setup.py"
echo '5cc5df3c801825553442a9114c7a7283929fd4c00907cc79727c36b519e19c97  '"$work/setup.py" | sha256sum -c -
opkg install "$work/fix.ipk"
python3 "$work/setup.py"
echo 'Installed. Restarting Enigma2 GUI only; TMDB key and channels are preserved.'
python3 - <<'RESTART'
import urllib.request
from http.client import RemoteDisconnected
try:
    with urllib.request.urlopen('http://127.0.0.1/api/powerstate?newstate=3', timeout=10) as response:
        response.read()
except RemoteDisconnected:
    pass  # the GUI closed its web server to restart
except Exception:
    print('Restart the GUI from the receiver menu to load the fix.')
RESTART
