SUMMARY = "XC dmxcsa prebuilt module for kernel 5.15.196"
LICENSE = "GPL-2.0-or-later"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/GPL-2.0-or-later;md5=fed54355545ffd980b814dab4a3b312c"
COMPATIBLE_MACHINE = "^xcyber$"
COMPATIBLE_DISTRO = "openatv"
PR = "r0.xc1"
PACKAGE_ARCH = "${MACHINE_ARCH}"
SRC_URI = "https://github.com/oe-alliance-kernels/dmxcsa-modules/releases/download/2.0-preview4/dmxcsa-gtxcombo-5.15.196.ko;name=module file://dmxcsa.init"
SRC_URI[module.sha256sum] = "0e5043a74e4331c5f50f9b246c7cc1775128d0b3fa3d88c976a1e205b8809198"
S = "${UNPACKDIR}"
inherit update-rc.d
INITSCRIPT_NAME = "dmxcsa"
INITSCRIPT_PARAMS = "start 66 S ."
RDEPENDS:${PN} = "kernel-image-5.15.196"
RPROVIDES:${PN} = "kernel-module-dmxcsa kernel-module-dmxcsa-5.15.196"
do_configure[noexec] = "1"
do_compile[noexec] = "1"
do_install() {
    install -d ${D}${nonarch_base_libdir}/modules/5.15.196/extra ${D}${sysconfdir}/init.d
    install -m 0644 ${UNPACKDIR}/dmxcsa-gtxcombo-5.15.196.ko ${D}${nonarch_base_libdir}/modules/5.15.196/extra/dmxcsa.ko
    install -m 0755 ${UNPACKDIR}/dmxcsa.init ${D}${sysconfdir}/init.d/dmxcsa
}
FILES:${PN} += "${nonarch_base_libdir}/modules/5.15.196/extra/dmxcsa.ko"
INHIBIT_PACKAGE_STRIP = "1"
INHIBIT_PACKAGE_DEBUG_SPLIT = "1"
INSANE_SKIP:${PN} += "already-stripped"
pkg_postinst:${PN}() {
    if [ -z "$D" ]; then
        depmod -a
        if ! grep -q '^dmxcsa ' /proc/modules; then /etc/init.d/dmxcsa start; fi
    fi
}
