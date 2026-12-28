"""Build the installable add-on zip locally, with the same contents as the GitHub release.

Run from anywhere:  python tools/build_zip.py <output folder>
Writes <output folder>/stellar_scene_forge.zip holding one folder, scene_forge/
(the add-on's id in Blender): the .py files, README.md, LICENSE, templates/, libraries/, xenoparts/.
"""
import os
import sys
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_ID = "scene_forge"
TREES = ("templates", "libraries", "xenoparts")
FILES = ("README.md", "LICENSE", "NOTICE.md")      # NOTICE.md: packed when it is in the repo


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python tools/build_zip.py <output folder>")
    out_dir = os.path.abspath(sys.argv[1])
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "stellar_scene_forge.zip")
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(os.listdir(REPO)):
            if name.endswith(".py") or name in FILES:
                zf.write(os.path.join(REPO, name), f"{ADDON_ID}/{name}")
                count += 1
        for tree in TREES:
            for folder, _dirs, files in os.walk(os.path.join(REPO, tree)):
                for name in sorted(files):
                    full = os.path.join(folder, name)
                    rel = os.path.relpath(full, REPO).replace(os.sep, "/")
                    zf.write(full, f"{ADDON_ID}/{rel}")
                    count += 1
    print(f"{out}: {count} files, {os.path.getsize(out) // (1024 * 1024)} MB")


if __name__ == "__main__":
    main()
