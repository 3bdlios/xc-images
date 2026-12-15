# XC OpenATV Obsidian Posters fix — 2026-12-15

Package: `enigma2-plugin-extensions-obsidian-posters`, version `1.1.0-r1.xc1`.

Fixes missing film posters where EPG supplies a translated name and an explicitly labelled original title. Extracts the original title and release year from dedicated EPG metadata; unrelated plot text remains unchanged. Keeps the existing TMDB key, channel list and cache. The full package retains the upstream files, artwork, translations, attribution and dependencies.

The one-time installer selects **In the infobar** and uses a writable USB/HDD if no folder is chosen, then restarts the GUI. The normal package upgrade preserves personal display/storage choices and requires a GUI restart. Users still need their own valid TMDB key and an Obsidian FHD skin. There is no automatic key distribution.

## Install

```sh
wget -qO- https://raw.githubusercontent.com/3bdlios/xc-images/main/sources/openatv/obsidian-posters/install.sh | sh
```

Alternatively install the package through Software Update; configure the poster folder and display mode in Obsidian Apps > Posters.

## Validation

- Parser checks: Polish original-title/year metadata for Her (2013) and Living (2022); unrelated plot text and unlabelled names remain unchanged.
- Upgraded a receiver from 1.1.0 using opkg; storage and infobar configuration saved successfully.
- Live receiver downloaded and displayed the correct Soul on Fire (2025) poster in the infobar; screenshot kept locally and excluded from publication.

Original author and notices remain in the package; this is an XC integration fix, not an upstream release. No subscriber credentials, API keys, device settings or crash logs are included.
