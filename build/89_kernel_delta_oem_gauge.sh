#!/usr/bin/env bash
# D50 (OEM Q5-WV8.02 factory gauge tables): boot-only data-only calibration
# candidate. Builds the d50 kernel. Never flashes a device.
set -euo pipefail
export Q5_KERNEL_TAG=d50
exec bash "$(dirname "$0")/75_kernel_delta_coherent_dma.sh" "$@"
