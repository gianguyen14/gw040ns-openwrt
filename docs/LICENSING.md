# Licences

## This repository

| Part | Licence |
|---|---|
| Scripts, tests and documents without a header of their own | MIT (`LICENSE`) |
| Kernel patches, drivers in `overlay/`, mt76 and fstools patches | that of the file they change; for new files the SPDX line, `GPL-2.0-only` or `GPL-2.0-or-later` |

Authors of patches taken from other projects are named in the patch.

## The firmware images

An image is OpenWrt with the packages of its `.manifest`, each under its own licence, mostly
GPL-2.0 and LGPL. The complete source of an image is

1. this repository at the commit in `BUILDINFO`,
2. OpenWrt and the feeds at the revisions in `BUILDINFO`,
3. the source archives in `evidence/sources.sha256`, which the build downloads.

`scripts/build-private.sh -r COMMIT` builds it again from these.

**Binary firmware in the images:** only what OpenWrt itself ships for the MT7916 (`mt7916_*.bin`,
from the mt76 repository, MediaTek's licence in its `firmware/LICENSE` allows redistribution
with that notice). The text goes with every release as `LICENSE.mediatek-firmware`.

**Not in the images and never in this repository:** firmware of the NPU, any file of the stock
firmware, calibration data, serial numbers, keys. The packaging script refuses them. An NPU
test needs the files of your own unit.

VNPT, iGate, MediaTek and Airoha are names of their owners, who have nothing to do with this
project.
