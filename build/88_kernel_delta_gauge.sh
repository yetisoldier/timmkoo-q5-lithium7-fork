#!/usr/bin/env bash
# D49 (oq-3 gauge calibration): measured ZCV/R-table transplant for the Q5 cell.
# Builds the d49 kernel. Never flashes a device.
set -euo pipefail
export Q5_KERNEL_TAG=d49
exec bash "$(dirname "$0")/75_kernel_delta_coherent_dma.sh" "$@"
