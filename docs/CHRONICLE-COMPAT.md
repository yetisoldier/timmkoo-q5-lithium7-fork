# Original Chronicle on Q5 / Android 7

The original `mattttvaughn/chronicle` 0.53.0 publisher release installs on API 25, but its Fresco decoder unconditionally references the API-26 `ColorSpace` class when reading image metadata, causing a crash after sign-in.

### Compatibility Build
To resolve this, a local compatibility build was created. It uses a guard to prevent the `ColorSpace` assignment on devices below API 26.

- **Provenance:** Based on the original GPL-3.0 source: [mattttvaughn/chronicle 0.53.0](https://github.com/mattttvaughn/chronicle/tree/0.53.0).
- **Signing:** This is an unofficial build signed with a local Q5 identity. It is **not** signed by the original publisher.
- **Updates:** Because the signing identity has changed, this build cannot update an existing publisher-signed installation. You must uninstall the original version first.

### Validation
- **Crash Fix:** The post-login `ColorSpace` crash was reproduced and successfully bypassed.
- **Access:** The previous compatibility build reached a managed Plex profile on the first reference unit. This is not a playback or offline-book test.
- **Status:** Playback and offline-book behavior are not yet claimed for this specific build.

### Availability
This client is optional and is not bundled in the firmware image. The [Q5 compatibility release](https://github.com/yetisoldier/timmkoo-q5-lithium7-fork/releases/tag/q5-chronicle-0.53.0-compat) provides the launch-tested APK, source bundle and SHA-256 checksums. The [local build script](../build/build_chronicle_compat.py), [original APK pin](../manifests/chronicle-compat.json) and [toolchain pins](../manifests/smali-tools.json) are available here. See the script’s `--help` for the required input APK, tool directory, local keystore and output directory. Keep the keystore and password private. Back up app data before uninstalling a differently signed build; uninstalling removes its local data. The tagged source’s Gradle version metadata differs from the publisher APK, so the build script uses the exact pinned publisher APK as input.
