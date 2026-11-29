#!/usr/bin/env bash
# D47 (m6 stable-mac): deterministic WLAN fallback MAC from the boot eMMC CID.
# Builds the d47 kernel. Never flashes a device.
set -euo pipefail
export Q5_KERNEL_TAG=d47
exec bash "$(dirname "$0")/75_kernel_delta_coherent_dma.sh" "$@"
