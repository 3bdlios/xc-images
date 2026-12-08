# OpenATV 8.0.1 — automatic dmxcsa dependency

Enigma2 xc6.1 changes package metadata only: its executable and Python payload are byte-for-byte identical to the tested xc6 package. It adds a mandatory dependency on dmxcsa >= 2.0-preview4-r0.xc1 so normal software updates install the module automatically.

The module targets kernel 5.15.196, was previously loaded without force and verified across a reboot on the test receiver. It registers a boot service and attempts loading on installation. This update does not alter OSCam credentials, SoftCSA settings or Stream Relay configuration, and is not claimed to fix the unresolved intermittent audio issue. No new receiver tests were performed.
