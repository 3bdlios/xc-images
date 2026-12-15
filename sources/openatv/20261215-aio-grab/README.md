# OpenATV XC screenshot fix — 2026-12-15

`aio-grab 2.0+git143+d63b2790+d63b2790eb-r0.xc4` recognizes `xcyber` and `xconn` in `/proc/stb/info/boxtype`, while retaining `gtcombo` and `gtxcombo`. Previously an XCONN image could capture only the OSD and return a blank image when the infobar was closed.

Rebuilt from oe-alliance/aio-grab commit `d63b2790eb`, retaining the prior XC vsync capture patch. The new patch only extends the board aliases; playback, decoder, Enigma2 and user configuration are unchanged. The binary uses the existing OpenATV aarch64 sysroot and original library dependencies. GPL-2.0-only; see source/LICENSE. The full corresponding main.c and both recipe patches are included.

Install using the receiver's online Software Update. A targeted shell update is:

```sh
opkg update && opkg install aio-grab
```

No reboot is needed. Capturing a decoded channel requires the channel to have a valid displayed frame; a black/scrambled service cannot produce a video screenshot.

Validation: tested the temporary source-built binary, upgraded the receiver through opkg, then captured TVR through OpenWebif's `/grab?format=png&r=960` endpoint and visually confirmed the channel image. The test screenshots are private local artifacts and are not published. Only the aio-grab stanza is replaced in the aarch64 feed indexes.
