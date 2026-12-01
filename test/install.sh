#!/bin/sh
# XC test update (not in the feed yet): Android once from Enigma2 MultiBoot and back,
# boot menu hidden by default, start from the XC SD card or USB drive first.
# Settings: Setup > System > XC boot options.
set -e
U=https://raw.githubusercontent.com/3bdlios/xc-images/main/test
cd /tmp
for p in xc-system_1.0-r4_xcyber.ipk xc-boot-files_1.0-r4_xcyber.ipk; do
	echo "Downloading $p"
	wget -O "$p" "$U/$p"
done
opkg install --force-reinstall /tmp/xc-system_1.0-r4_xcyber.ipk /tmp/xc-boot-files_1.0-r4_xcyber.ipk
rm -f /tmp/xc-system_1.0-r4_xcyber.ipk /tmp/xc-boot-files_1.0-r4_xcyber.ipk
# A restart from Android must come back to the XC boot drive.
if [ "$(/usr/sbin/xc-boot-env status)" = off ]; then
	/usr/sbin/xc-boot-env enable >/dev/null && echo "Start from the boot drive first: on"
fi
echo "XC test update installed. Restart the GUI (Standby > Restart GUI)."
