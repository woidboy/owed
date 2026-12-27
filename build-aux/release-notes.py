#!/usr/bin/env python3
"""Print the notes of one release from the metainfo file as Markdown.

Usage: release-notes.py METAINFO VERSION
Fails if the version is not listed, so a release cannot go out without
notes or with a version that does not match the app."""

import sys
import xml.etree.ElementTree as ET

path, version = sys.argv[1], sys.argv[2]
for release in ET.parse(path).getroot().iter("release"):
    if release.get("version") != version:
        continue
    lines = []
    description = release.find("description")
    for element in description if description is not None else []:
        if element.tag == "p":
            lines += ["".join(element.itertext()).strip(), ""]
        elif element.tag in ("ul", "ol"):
            lines += [f"- {''.join(li.itertext()).strip()}" for li in element]
            lines.append("")
    print("\n".join(lines).strip())
    break
else:
    sys.exit(f"Version {version} is not in {path}")
