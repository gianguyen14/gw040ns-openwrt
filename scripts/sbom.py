#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Bill of materials of an image, SPDX 2.3 as JSON: every package of the manifest with its
version, licence and home page as the build system knows them.
usage: sbom.py MANIFEST PACKAGEINFO NAME > sbom.spdx.json      PACKAGEINFO: tmp/.packageinfo"""
import hashlib, json, re, sys, time
manifest, info, name = sys.argv[1:]
meta, src, cur = {}, {}, None
for l in open(info, encoding="utf-8", errors="replace"):
    k, _, v = l.rstrip("\n").partition(": ")
    if k == "Source-Makefile":
        src, cur = {"makefile": v}, None
    elif k == "Package":
        cur = meta.setdefault(v, dict(src))
        meta.setdefault(re.sub(r"[0-9.]+$", "", v), cur)
    elif cur is not None and k in ("License", "URL", "Version", "Source"):
        cur.setdefault(k, v)
    elif cur is not None and k == "ABI-Version":
        cur["abi"] = v
text = open(manifest).read()
pkgs, missing = [], []
for l in text.splitlines():
    p, _, v = l.partition(" - ")
    m = meta.get(p) or meta.get(re.sub(r"[-0-9.]+$", "", p)) or next((x for n, x in meta.items() if x.get("abi") and p == n + x["abi"]), None)
    if m is None and p == "kernel":
        m = {"License": "GPL-2.0-only", "URL": "https://www.kernel.org/"}
    if m is None:
        missing.append(p); m = {}
    lic = m.get("License", "").strip()
    pkgs.append({"SPDXID": "SPDXRef-" + re.sub(r"[^A-Za-z0-9.-]", "-", p), "name": p, "versionInfo": v, "downloadLocation": "NOASSERTION", "filesAnalyzed": False,
                 "licenseConcluded": "NOASSERTION", "licenseDeclared": "NOASSERTION", "copyrightText": "NOASSERTION",
                 **({"licenseComments": "PKG_LICENSE: " + lic} if lic else {}), **({"homepage": m["URL"]} if m.get("URL", "").startswith("http") else {}),
                 **({"sourceInfo": m["makefile"]} if m.get("makefile") else {}),
                 "externalRefs": [{"referenceCategory": "PACKAGE-MANAGER", "referenceType": "purl", "referenceLocator": "pkg:apk/openwrt/%s@%s?arch=arm_cortex-a7" % (p, v)}]})
doc = {"spdxVersion": "SPDX-2.3", "dataLicense": "CC0-1.0", "SPDXID": "SPDXRef-DOCUMENT", "name": name,
       "documentNamespace": "https://github.com/gianguyen14/gw040ns-openwrt/sbom/%s-%s" % (name, hashlib.sha256(text.encode()).hexdigest()[:16]),
       "creationInfo": {"created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "creators": ["Tool: gw040ns-openwrt/scripts/sbom.py"]},
       "packages": pkgs, "relationships": [{"spdxElementId": "SPDXRef-DOCUMENT", "relationshipType": "DESCRIBES", "relatedSpdxElement": p["SPDXID"]} for p in pkgs]}
json.dump(doc, sys.stdout, indent=1); print()
print("%d packages, %d with a licence, not known to the build system: %s" % (len(pkgs), sum("licenseComments" in p for p in pkgs), " ".join(missing) or "none"), file=sys.stderr)
