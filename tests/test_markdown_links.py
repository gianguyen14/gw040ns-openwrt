#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Verify all relative Markdown links and local image assets exist on disk."""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINK_RE = re.compile(r'\[[^\]]*\]\(([^)]+)\)|<img[^>]+src=["\']([^"\']+)["\']')


def collect_md_files():
    files = []
    for name in ('README.md', 'README.en.md', 'CHANGELOG.md'):
        p = os.path.join(ROOT, name)
        if os.path.isfile(p):
            files.append(p)
    docs_dir = os.path.join(ROOT, 'docs')
    for dp, _, fns in os.walk(docs_dir):
        for fn in sorted(fns):
            if fn.endswith('.md'):
                files.append(os.path.join(dp, fn))
    return files


def main():
    md_files = collect_md_files()
    checked = 0
    errors = []

    for md in md_files:
        rel_md = os.path.relpath(md, ROOT)
        base_dir = os.path.dirname(md)
        text = open(md, encoding='utf-8').read()
        for m in LINK_RE.finditer(text):
            target = (m.group(1) or m.group(2) or '').strip()
            if not target or target.startswith(('http://', 'https://', 'mailto:', '#')):
                continue
            path_part = target.split('#', 1)[0].strip()
            if not path_part:
                continue
            resolved = os.path.normpath(os.path.join(base_dir, path_part))
            checked += 1
            if not os.path.exists(resolved):
                errors.append(f'{rel_md}: broken link -> {target}')

    if errors:
        for err in errors:
            print(f'ERROR: {err}', file=sys.stderr)
        sys.exit(1)

    print(f'[PASS] Verified {checked} relative links/assets across {len(md_files)} Markdown files')


if __name__ == '__main__':
    main()
