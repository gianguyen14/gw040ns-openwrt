#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Keep the vector/case counts and SHA-256 block of docs/twin-handoff.md
generated from the data files. Usage: gen-twin-stats.py [--check]"""
import hashlib, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(ROOT, "docs", "twin-handoff.md")
FILES = ("tests/twin/ppe_vectors.json", "tests/twin/en7523-ppe-twin.json",
         "tests/twin/ppe_ref_model.py")
B, E = "<!-- BEGIN GENERATED:twin-stats -->", "<!-- END GENERATED:twin-stats -->"


def block():
    vec = json.load(open(os.path.join(ROOT, FILES[0])))["vectors"]
    profiles = sorted({p for v in vec for p in v["expect_by_profile"]})
    cases = sum(len(v["expect_by_profile"]) for v in vec)
    out = [B, "",
           "%d vectors, %d profiles (%s), %d cases." %
           (len(vec), len(profiles), ", ".join(profiles), cases), "",
           "Vector IDs: " + ", ".join(v["id"] for v in vec), "", "```"]
    for f in FILES:
        h = hashlib.sha256(open(os.path.join(ROOT, f), "rb").read()).hexdigest()
        out.append("  %s  %s" % (h, f))
    out += ["```", "", E]
    return "\n".join(out)


def main():
    s = open(DOC).read()
    if B not in s or E not in s:
        sys.exit("markers missing in docs/twin-handoff.md")
    i, j = s.index(B), s.index(E) + len(E)
    new = s[:i] + block() + s[j:]
    if "--check" in sys.argv:
        if new != s:
            sys.exit("docs/twin-handoff.md generated block is stale: run scripts/gen-twin-stats.py")
        print("twin-handoff stats current")
    else:
        open(DOC, "w").write(new)


main()
