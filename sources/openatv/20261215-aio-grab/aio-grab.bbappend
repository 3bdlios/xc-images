# XC video capture: vsync-safe capture and hardware identity aliases.
FILESEXTRAPATHS:prepend := "${THISDIR}/aio-grab:"
SRC_URI:append:xcyber = " file://0001-GTX-capture-the-video-frame-at-the-end-of-its-vsync.patch file://0002-recognize-xcyber-xconn.patch"
PR:append:xcyber = ".xc4"
