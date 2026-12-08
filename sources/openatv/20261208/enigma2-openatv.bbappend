# OpenATV 8.0 stable upstream checked 2026-12-08; RAM timeshift patch 0003 is now upstream.
# OpenATV only: other distros (OpenBH) build their own enigma2.
SRCREV:openatv = "a11d109d4aecd20e4da7a0f300777781c812e42f"
FILESEXTRAPATHS:prepend := "${THISDIR}/enigma2:"
SRC_URI:append:openatv = " file://0001-xc-timeshift-position-and-fb-address.patch file://0002-network-password-release-console-after-callback.patch file://0004-GTX-wind-the-timeshift-and-recordings-by-key-frames.patch file://0005-GTX-Zap-mode-black-or-hold-screen-on-a-channel-chang.patch file://0006-SystemInfo-HDMI-CEC-settings-with-the-Linux-CEC-adap.patch file://0007-GTX-audio-plugins-keep-the-PCR-and-descrambling-of-the-TV-audio.patch file://0008-GTX-start-a-young-time-shift-at-the-start-of-the-recording.patch file://0009-GTX-release-the-video-pause-with-the-decoder.patch file://0010-GTX-register-a-scrambled-channel-again-after-AudioShift.patch file://0011-GTX-keep-the-picture-delay-of-a-paused-time-shift.patch file://0012-GTX-keep-the-PCR-when-a-plugin-hides-the-audio-device.patch file://0013-timeshift-optional-eit.patch"
# XC feed updates of the same source revision
PR:append:openatv = ".xc6"

# XC: the X-CYBER takes every GTX Combo code path of enigma2 under its own name.
# /proc/stb/info/model (MultiBoot) comes from the kernel and stays as it is.
do_configure:prepend:xcyber() {
    sed -i "s/gtxcombo/xcyber/g" ${S}/configure.ac
    grep -rlZ 'gtxcombo' ${S}/lib/python --include=*.py | grep -zv 'Tools/MultiBoot.py' | \
        xargs -0 -r sed -i -e "s/\"gtxcombo\"/\"xcyber\"/g" -e "s/'gtxcombo'/'xcyber'/g"
}

# Same kernel headers dependency as gtcombo/gtxcombo (checked by machine name there).
do_compile[depends] += "${@'virtual/kernel:do_shared_workdir' if d.getVar('MACHINE') == 'xcyber' else ''}"

# XC names of the GTMedia programs, devices and run files used by enigma2.
inherit ${@'xc-rename' if d.getVar('MACHINE') == 'xcyber' else ''}
RDEPENDS:${PN}:remove:xcyber = "gtx-dreamaudiod gtx-transcode gtx-hdmimode"
RDEPENDS:${PN}:append:xcyber = " xc-dreamaudiod xc-transcode xc-hdmimode"
RDEPENDS:enigma2-plugin-extensions-quadpip:remove:xcyber = "gtx-mosaic"
RDEPENDS:enigma2-plugin-extensions-quadpip:append:xcyber = " xc-mosaic"
# xc-rename turns the source's GTX_DVB_AV guards into XC_DVB_AV: define that one
# too, or all GTMedia decoder/demux code is left out (no picture on any channel).
CPPFLAGS:append:xcyber = " -DXC_DVB_AV"

# XC: plugin audio (ALSA device 0) to HDMI with the receiver volume: xc-system's
# libxc-alsa-hdmi preloaded into enigma2. In enigma2.sh itself, so an enigma2
# update installed after xc-system does not drop it.
do_install:append:xcyber() {
    if ! grep -q libxc-alsa-hdmi ${D}${bindir}/enigma2.sh && ! grep -q '^#check for receiver specific passthrough helper lib' ${D}${bindir}/enigma2.sh; then
        # OpenBH: before the sync after the LIBS
        sed -i '/^sync$/i # XC: plugin audio from ALSA device 0 to HDMI (device 2), with the receiver volume\nif [ -e /usr/lib/libxc-alsa-hdmi.so ]; then\n\tLIBS="$LIBS /usr/lib/libxc-alsa-hdmi.so"\nfi\n' ${D}${bindir}/enigma2.sh
    fi
    if ! grep -q libxc-alsa-hdmi ${D}${bindir}/enigma2.sh; then
        sed -i '/^#check for receiver specific passthrough helper lib/i # XC: plugin audio from ALSA device 0 to HDMI (device 2), with the receiver volume\nif [ -e /usr/lib/libxc-alsa-hdmi.so ]; then\n\tLIBS="$LIBS /usr/lib/libxc-alsa-hdmi.so"\nfi\n' ${D}${bindir}/enigma2.sh
        grep -q libxc-alsa-hdmi ${D}${bindir}/enigma2.sh
    fi
}

# SoftCSA loads the runtime library dynamically; install it with OpenATV updates.
RDEPENDS:${PN}:append:openatv:xcyber = " libdvbcsa"
