"""Check OSF clips on disk before they go into a pack.

Run from anywhere:  python tools/check_clips.py <folder or .gltf> [...]
Folders are searched for .gltf files, subfolders included. Each failing clip is named with
what is wrong; the exit code is 1 if any clip fails, so a pack build stops on it.
Checks (clipfix.check_gltf): no rotation, scale or matrix on the export root, and the
body animation first. A leftover temp animation is only a warning.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clipfix  # noqa: E402


def clip_paths(args):
    for arg in args:
        if os.path.isdir(arg):
            for folder, _dirs, files in os.walk(arg):
                for name in sorted(files):
                    if name.lower().endswith(".gltf"):
                        yield os.path.join(folder, name)
        else:
            yield arg


def check(args, out=sys.stdout):
    """Check the clips; returns (checked, failed) counts."""
    checked = failed = 0
    for path in clip_paths(args):
        checked += 1
        try:
            problems, warnings = clipfix.check_file(path)
        except (OSError, ValueError) as err:
            problems, warnings = [f"cannot read it: {err}"], []
        if problems:
            failed += 1
            out.write(f"FAIL {path}: {'; '.join(problems)}\n")
        for warning in warnings:
            out.write(f"warn {path}: {warning}\n")
    out.write(f"{checked} clip(s) checked, {failed} failed\n")
    return checked, failed


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: python tools/check_clips.py <folder or .gltf> [...]")
    checked, failed = check(sys.argv[1:])
    if failed or not checked:
        sys.exit(1)


if __name__ == "__main__":
    main()
