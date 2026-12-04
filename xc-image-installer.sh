#!/bin/sh
# XC Image Installer for the XC X-CYBER (OpenATV and OpenBH): installs the plugin, or updates it.
#   wget -qO- https://raw.githubusercontent.com/3bdlios/xc-images/main/xc-image-installer.sh | sh
FEED=https://raw.githubusercontent.com/3bdlios/xc-images/main/feed/all
PKG=enigma2-plugin-extensions-xcimageinstaller
TMP=/tmp/xc-image-installer.ipk
echo "XC Image Installer: checking the newest version..."
FILE=$(wget -qO- "$FEED/Packages.gz?t=$(date +%s)" | gunzip 2>/dev/null | awk -v p="$PKG" '$0 == "Package: " p {f = 1} f && /^Filename:/ {print $2; exit}')
if [ -z "$FILE" ]; then
	echo "The XC feed could not be read. Check the internet connection."
	exit 1
fi
wget -qO "$TMP" "$FEED/$FILE" || { echo "The download failed."; rm -f "$TMP"; exit 1; }
if opkg install --force-reinstall "$TMP"; then
	rm -f "$TMP"
	echo "XC Image Installer is installed: Plugins > XC Image Installer"
	echo "Enigma2 restarts now."
	sleep 2
	wget -qO- "http://127.0.0.1/api/restarte2" >/dev/null 2>&1 || killall enigma2
else
	rm -f "$TMP"
	echo "The installation failed."
	exit 1
fi
