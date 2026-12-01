#!/bin/sh
# XC test update (not in the feed yet): Android once from Enigma2 MultiBoot,
# boot menu hidden by default (Setup > System > Boot menu at startup).
set -e
U=https://raw.githubusercontent.com/3bdlios/xc-images/main/test
cd /tmp
for p in xc-system_1.0-r3_xcyber.ipk xc-boot-files_1.0-r3_xcyber.ipk; do
	wget -q -O "$p" "$U/$p"
done
opkg install --force-reinstall /tmp/xc-system_1.0-r3_xcyber.ipk /tmp/xc-boot-files_1.0-r3_xcyber.ipk
rm -f /tmp/xc-system_1.0-r3_xcyber.ipk /tmp/xc-boot-files_1.0-r3_xcyber.ipk
echo "XC test update installed. Restart the GUI (Standby > Restart GUI)."
