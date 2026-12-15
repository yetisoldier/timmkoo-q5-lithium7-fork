# Follow-up for a later release: restore the Wi-Fi-only boot tweak on the d47 kernel base

Recorded 2026-12-15 during the v1.0.4 packaging work. Not part of v1.0.4, which deliberately
ships the published v1.0.3 boot image unchanged (sha256 96e0418e...).

## Observation

- `build/patch_wifi_only_boot.py` produces the R4 "Wi-Fi-only" boot: the phone-modem services
  `ccci_fsd` and `ccci_mdinit` are set not to start. v1.0.1 shipped that state.
- The boot image published as v1.0.3 (d47), and running on the device today, does not carry it:
  `init.modem.rc` there is byte-identical to the stock modem-enabled donor (sha256 of that file
  272bc3996cee92197debfa8c0979c9433ff0c1ce037df5cb0a9b98db8a2d8a58). The d47 image was repacked over
  a pre-R4 ramdisk base.
- On the device (2026-12-15): `init.svc.ccci_fsd=running`, `init.svc.ccci_mdinit=running`; no
  restart loop seen in the recent log buffer.
- `build/package_checkpoint.py` asserted the R4 state and refused the d47 image. It now accepts
  either the R4 state or exactly that published d47 state (pinned by hash) and prints a warning.

## Why it matters

Two modem daemons run on a Wi-Fi-only player. That is a correctness regression relative to
v1.0.1's stated "Wi-Fi-only" behaviour, and a possible small cost to battery and wake-ups. The
effect has not been measured.

## Proposed work (needs a design pass before implementation)

1. Re-apply the Wi-Fi-only change on top of the d47 ramdisk (the R4 patch against the current base,
   not the old one), keeping every D45 to D47 change intact.
2. Measure: idle drain and wake-up counts with and without the change, over one overnight period
   each, screen off.
3. Ship only as a kernel (boot image) release, with the full boot-image validation used for
   v1.0.2 and v1.0.3.

## Evidence pointers

- Commit fb9ce40 on branch m7-wifi-rejoin (the packager change and its reason).
- `.specs/forge-m7-wifi-rejoin-report.md` section 10.3.
