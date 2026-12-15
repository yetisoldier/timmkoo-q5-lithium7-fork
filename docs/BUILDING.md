# Build and provenance

v1.0.1 targets only the Q5 Gen 7 / Q5 Mint MT6582 profile. It combines
the D43 kernel/R4 ramdisk with a newly generated versioned system image.
It is an Android binary port; this repository is not a full AOSP source tree.

To reproduce the immutable v1.0.0 release, use the `v1.0.0` tag. Current source
also applies post-release Wi-Fi-only/ART defaults and D43 Wi-Fi reconnection
support. See `PERFORMANCE-BRINGUP.md` and `WIFI-BRINGUP.md`; do not replace
existing v1.0.0 release assets. Use the matching tagged source and release manifest for v1.0.1.

Use Linux/WSL, Python 3.11+, debugfs/e2fsck, Java, a host C compiler with ASan/UBSan,
and the pinned ARM EABI GCC 4.8
toolchain. Windows runs the Python app builder with aapt through WSL Ubuntu.
Do not run the older M1a audio-HAL substitution pipeline on this working profile.

## Kernel

Source anchor: `heyrudra/android_kernel_micromax_a106` at
`96e535524cb10b9e3d9ea2d0e69599726605ae8e`. Ordered changes are in
`build/kernel-d43.series`. The bundled compiler is arm-eabi GCC 4.8.

```sh
Q5_BUILD_WORK=/path/to/new/work bash build/82_kernel_persistent_wifi.sh \
  /path/to/pinned-kernel-checkout /path/to/reference-boot.img
python3 build/patch_fm_boot_node.py out/boot-d43.img out/boot-d43-r1.img
python3 build/patch_usb_boot.py out/boot-d43-r1.img out/boot-d43-r2.img
python3 build/patch_codec_boot.py out/boot-d43-r2.img out/boot-d43-r3.img
python3 build/patch_wifi_only_boot.py out/boot-d43-r3.img out/boot-d43-r4.img
```

The release's corresponding-source archive contains the already patched
`kernel-3.10` tree. Configure it with `q5_defconfig`, use an out-of-tree build
directory, then build `zImage` with ARCH=arm and CROSS_COMPILE pointing to that
toolchain. Kernel compilation does not reproduce the proprietary userspace.

## System components

- `build/build_branding.py`: user artwork to boot/logo/default wallpaper.
- `build/build_home_gestures.py`: pinned framework inputs and F1–F7 patches.
- `build/build_wifi_only.py`: voice/SMS capability resources, applied after
  branding by the system defaults builder. `ro.radio.noril=true` removes mobile
  network support and its lock-screen carrier text; Wi-Fi remains available.
- `build/q5-wifi-address.sh` and its init hook: per-device persistent MAC fallback
  for D43, plus bounded saved-network startup recovery. No device MAC is bundled.
- `build/q5-wifi-rejoin.sh` and its init hook: bounded rejoining of eligible saved
  networks when disconnected (v1.0.4 test build).
- `build/build_lineage_fm.py`: pinned Lineage receiver, private app UID and
  corrected original Lithium JNI. Retains software rendering.
- `build/build_media_compat.py`: pinned media donors and the codec-only native
  helper. The original shared audio HAL and graphics M4U library stay unchanged.
- `build/fetch_webview.py`: verifies the pinned source pointer and LFS object.
- Audio Recorder APK: pinned in `manifests/optional-apps.json`; matching source
  is a release asset. Signing keys are local and never included in this repo.

### v1.0.4 Delta Build Route
The v1.0.4 system image is built using a delta route to ensure minimal changes:
1. **Base:** The official v1.0.1 image is pinned by hash as the base.
2. **Delta:** `build/84_system_delta_wifi_rejoin.py` applies the delta, including the pinned m5 SettingsProvider, the two new rejoin helper files, and updated version stamps.
3. **Verification:** The resulting image is compared file-by-file against a real device partition using `build/85_device_partition_compare.py` to ensure no unintended modifications.

This delta route was used for the v1.0.4 test image because the nine inputs for a full build were unavailable on this host. Forge corrected the full builder's gate-6 recorder-path allowlist and tested it against the v1.0.1 record; a full nine-input image has not been rebuilt here.

See FM-BRINGUP.md, MEDIA-BRINGUP.md and CURRENT-STATUS.md for donor paths, hashes,
build commands and validation. The `reference-firmware` release archives Mint
and Lithium reference files; it is not a universal device restore image.

Generate a separate raw ext4 system copy, never modify the donor:

```sh
python3 build/apply_system_defaults.py --input /path/to/pinned-system-snapshot.img \
  --out out/system-q5gen7-development.img --branding out/branding \
  --gestures out/framework-v4-navigation --fm out/fm-lineage-render/FMRadio.apk \
  --recorder /path/to/AudioRecorder-3.5.23.apk --media out/media-compat-v2 \
  --webview /path/to/Lineage-WebView-119.apk \
  --signin out/plex-signin-v1/Q5PlexSignIn.apk --release-version 1.0.1
```

The defaults builder verifies donor/component hashes, creates release metadata,
applies labels and runs filesystem checks. Package the matching boot, system,
3 MiB padded logo and Mint scatter with `build/package_checkpoint.py` using
`--out out/Q5-Gen7-development`. Use the matching D43/R4 boot. Include the other
required arguments shown by `--help`. It produces manifests, checksums, customer
documentation and the recovery installer, verifies ZIP CRCs and never flashes.
For a future official release, pass its new `--release-version` to both the
defaults builder and packager, then publish matching source and checksums.

The APK signature timestamp may change a rebuilt APK hash. Use the supplied
release checksums for exact artifact verification. Historical development
archives are not substitutes for the v1.0.0 release.

## v1.0.1 inputs

The official system build starts from the unmodified v1.0.0 raw system image
(SHA-256 `0b5769d4ab571f6b028d93e30fe11faaba67504cb850df15fb18520d74ea95fe`).
Build the restricted helper with `python build/build_plex_signin.py --help`;
its pinned tools and source hashes are checked by the defaults builder.
Use `--release-version 1.0.1` on both system builder and packager, D43/R4 boot
and the matching source archive. Local signing keys are never published.
The optional Chronicle compatibility builder patches only its pinned publisher
APK; it is separate from the ROM and uses a distinct local signing identity.
