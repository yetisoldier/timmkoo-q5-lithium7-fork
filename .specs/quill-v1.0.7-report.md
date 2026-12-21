# Quill Task Report — v1.0.7 Release Documentation Update
Date: 2026-12-20
Task: Apply owner-acceptance decision to documentation.

## Changes Applied

### 1. `docs/releases/v1.0.7.md`
- **Title:** Changed from `(Experimental Prerelease / TEST build)` to `v1.0.7`.
- **Status:** Replaced "experimental TEST build" warning with stable release status.
- **Soak Gate:** Updated status to "Accepted by Owner" based on run-2 evidence (2 d 04 h 20 m on battery, 0.73 % awake, clean 000 shutdown).
- **Verdict:** Preserved `FAIL-exhaustion` formal analyzer verdict, adding the owner-acceptance fact beside it.
- **Limitations:** Updated "No passing gate attempt" to reflect that the release is stable by owner acceptance despite the lack of a formal PASS.

### 2. `README.md`
- **Hero/Status:** Replaced v1.0.5 experimental prerelease claim with v1.0.7 stable release status.
- **Firmware Bundle:** Clarified that v1.0.7 uses the v1.0.5 ZIP (identical images).
- **Wi-Fi Bullet:** Updated to show 48-hour soak is accepted by owner in v1.0.7; second-network auto-rejoin remains pending.
- **Installation:** Updated "experimental v1.0.5 prerelease" to "v1.0.7 release".
- **Limitations:** Updated "v1.0.5 Prerelease Limitations" to "v1.0.7 Release Limitations" and marked the 48-hour soak as accepted.

### 3. `CURRENT-STATUS.md`
- **v1.0.7 Block:** Updated status from "tooling/gate delta" and "TEST build" to "stable release". Added owner acceptance of 48 h battery/standby on run-2 evidence. Preserved `FAIL-exhaustion` verdict.

### 4. Global Documentation Cleanup
- **`docs/INSTALL.md`:** Removed "experimental" labels from v1.0.5 references, identifying it as the image baseline for the current release.
- **`README.md`:** Removed "prerelease" from v1.0.5 release notes links.
- **Historical Notes:** Left v1.0.5/v1.0.6 historical notes untouched where they describe their own time.

## Verification
- [x] No claims that the soak gate formally PASSED.
- [x] No claims that the second-network test passed.
- [x] All updated links and anchors resolve.
- [x] No code, tests, or fixtures modified.
