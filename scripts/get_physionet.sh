#!/usr/bin/env bash
# Download the PhysioNet "sleep-accel" dataset (Walch et al. 2019) used to train the sleep-stage model.
# License: Open Data Commons Attribution License v1.0 (ODC-By 1.0). The data and the trained weights
# stay in models/ and are never committed.
set -euo pipefail
DEST="${OWNBAND_MODELS_DIR:-models}/physionet"
mkdir -p "$DEST"
cd "$DEST"
if ! ls -d */labels >/dev/null 2>&1; then
  curl -fL -o sleep-accel.zip https://physionet.org/content/sleep-accel/get-zip/1.0.0/
  unzip -q sleep-accel.zip && rm sleep-accel.zip
fi
echo "dataset ready in $DEST"
