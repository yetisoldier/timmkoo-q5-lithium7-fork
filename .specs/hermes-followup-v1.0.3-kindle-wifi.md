# Hermes follow-up — v1.0.3 — Kindle app + Wi-Fi default (non-kernel workstreams)

Companion to `hermes-brief-v1.0.3-stable-mac.md`. These two items ride along with the
MAC-fix flash but need no kernel design.

## 1. Kindle app (side-load)

- Target: **Kindle 8.51.1.0(1.3.272119.0)**, `com.amazon.kindle`, version code 1221337088.
- Variant: **armeabi-v7a** (device is ARMv7 / MT6582 Cortex-A7), min Android 5.0 (API 21),
  so it runs on the Q5's Android 7.1.2 (API 25).
- Size 62.06 MB (65,077,639 bytes). Nov 22, 2022. This is the NEWEST arm-v7a Kindle that
  still supports Nougat; newer builds require Android 9/10/11.
- Download page (APKMirror):
  https://www.apkmirror.com/apk/amazon-mobile-llc/amazon-kindle/amazon-kindle-8-51-1-01-3-272119-0-release/amazon-kindle-8-51-1-01-3-272119-0-2-android-apk-download/
- **Blocked:** direct curl returns HTTP 403 (Cloudflare WAF). Fetch it via browser
  automation (Firecrawl `--browser`, or CDP Chrome) during the flash phase. Verify the
  APK's SHA-256 against the APKMirror listing before installing.
- Fallbacks if 8.51.1.0 misbehaves: 8.2.0.78 (Jul 2018, min 4.4) or 7.7.0.122 (Jan 2017,
  min 4.1).
- Install via `adb install` (device has root adbd; network ADB works when awake).
- Note for Eric (flagged, no explicit answer yet): the Kindle app has in-app store
  browsing, a mild exception to the device's browser/web lockdown. Proceeding with the
  standard app unless told otherwise.

## 2. Wi-Fi "always connected" as default

Already implemented, needs build+flash only (no code change):
- `build/apply_system_defaults.py` asserts the SettingsProvider donor carries
  `def_wifi_sleep_policy=0` (read_named_values / settingsprovider).
- `build/patch_arsc_values.py` T2 patches `def_wifi_sleep_policy=0` into SettingsProvider.apk.
- The built system image with this default was never flashed (per v1.0.2 release notes);
  the live device was set at runtime via `settings put global wifi_sleep_policy 0` on
  2026-11-28 (works but is not baked into the image). Rebuild the system image via
  `apply_system_defaults.py` and flash alongside the kernel to make it a true default.
