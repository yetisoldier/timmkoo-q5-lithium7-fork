# Optional audiobook and music clients

These clients are installed separately; none are bundled in the ROM. Account
credentials and private diagnostics are not part of this repository/release.
**Caution:** Always verify APK checksums before installing apps from unknown sources.

| Client | Version | Source / Verification | Q5 Android 7 Result |
|---|---|---|---|
| **Audiobookshelf** | v0.14.2-beta | [GitHub Releases](https://github.com/advplyr/audiobookshelf-app/releases/download/v0.14.2-beta/app-release.apk) <br> SHA256: `eb19d37c060a40e32329f7e51e4d5c9c1c269432c14cae68575a09d822b163d1` | Previously tested. Connects to an Audiobookshelf server, not Plex. |
| **Plexamp** | 4.12.4 | [Official Site](https://www.plex.tv/plexamp/) or [APK.now](https://apk.now/apk/plex-inc/plexamp/plexamp-4-12-4-release/) <br> APKM Digest: `351b797200cd32b896ff2cf06c04ef5539975468b842deecef6e34d42f76a0ba` | Installed. Requires split install (base + armeabi-v7a + language + density). Use Flat background and Android animations off. |
| **Apple Music** | 4.7.2 | [AndroidAPKS (Third-party)](https://androidapks.com/apple-music/com-apple-android-music/old/) <br> SHA256: `83d3d06a65995ff6e3d97ef99afed6b76efd1199afaff6791abf49256b52b787` | Verified playback. Workaround: Turn **Motion off** and **Reduce Player Motion on** to avoid artwork codec failure. |
| **Chronicle** | 0.53.0 | [Compatibility notes and build recipe](CHRONICLE-COMPAT.md) | Rebuilt locally for API 25. See [CHRONICLE-COMPAT.md](CHRONICLE-COMPAT.md). |

## Notes on Installation
- **Plexamp:** This build is 324001157. Verify the APKM digest, extract it locally, and use `adb install-multiple` with its base, `armeabi-v7a`, language and matching display-density APKs (check `adb shell wm density`). Verify each split’s publisher signature before installing. Do not install the archive as a single APK.
- **Apple Music:** Check build 1378, the universal `armeabi-v7a`-compatible variant, and the publisher signature. Install this single APK with `adb install`.
- **Availability:** Audiobookshelf links to the unchanged publisher asset. Plexamp and Apple Music are also unchanged publisher-signed apps; this project does not rehost their binaries.
- **Chronicle:** The compatibility build is unsigned by the original publisher. It cannot update an original or differently signed installation.
- **General:** Google Play services are not bundled.
