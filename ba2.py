"""Read files out of Starfield general (GNRL) .ba2 archives.

Pure Python, read only. Used to unpack a few files from the user's own installed
mods into a local cache; nothing read here is ever written into the add-on or a pack.

Layout (BTDX): header magic "BTDX", version, type "GNRL", file count, name table
offset; version 2 adds 8 bytes, version 3 adds 12 (the last 4 = compression method).
Then one 36-byte record per file: name hash, extension, folder hash, flags, data
offset (u64), packed size, unpacked size, 0xBAADF00D. Packed size 0 = stored.
The name table holds one u16-length-prefixed path per file, in record order.
"""
import os
import struct
import zlib

GNRL = b"GNRL"
RECORD = struct.Struct("<I4sIIQIII")


class Ba2Error(Exception):
    pass


class Archive:
    def __init__(self, path):
        self.path = path
        self.entries = {}  # lower-case path with "/" -> (offset, packed, unpacked)
        with open(path, "rb") as fh:
            head = fh.read(24)
            if len(head) < 24:
                raise Ba2Error(f"{path}: too short")
            magic, version, kind, count, names_at = struct.unpack("<4sI4sIQ", head)
            if magic != b"BTDX":
                raise Ba2Error(f"{path}: not a .ba2")
            if kind != GNRL:
                raise Ba2Error(f"{path}: {kind!r} archive, only GNRL is read")
            self.version = version
            self.method = 0
            if version in (2, 3):
                extra = fh.read(8 if version == 2 else 12)
                if version == 3:
                    self.method = struct.unpack_from("<I", extra, 8)[0]
            elif version != 1:
                raise Ba2Error(f"{path}: version {version} not known")
            records = [RECORD.unpack(fh.read(RECORD.size)) for _ in range(count)]
            fh.seek(names_at)
            for rec in records:
                n = struct.unpack("<H", fh.read(2))[0]
                name = fh.read(n).decode("utf-8", "replace")
                self.entries[norm(name)] = (rec[4], rec[5], rec[6])

    def names(self):
        return list(self.entries)

    def has(self, name):
        return norm(name) in self.entries

    def read(self, name):
        offset, packed, unpacked = self.entries[norm(name)]
        with open(self.path, "rb") as fh:
            fh.seek(offset)
            data = fh.read(packed if packed else unpacked)
        if not packed:
            return data
        if self.version == 3 and self.method == 3:
            raise Ba2Error(f"{self.path}: LZ4 compressed archives are not supported yet")
        out = zlib.decompress(data)
        if len(out) != unpacked:
            raise Ba2Error(f"{self.path}: {name} unpacked to {len(out)} bytes, expected {unpacked}")
        return out


def write_whole(path, data):
    """2.5.85 (review 25): a cache file is written under another name and renamed, so a copy cut
    short (Blender closed, the disk full) never leaves a short file that every later import reuses."""
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def norm(name):
    return name.replace("\\", "/").lower().lstrip("/")


class ArchiveSet:
    """Several archives searched in order (later archives win, like the game's load order)."""

    def __init__(self, paths):
        self.archives = [Archive(p) for p in paths]

    def find(self, name):
        for arc in reversed(self.archives):
            if arc.has(name):
                return arc
        return None

    def read(self, name):
        arc = self.find(name)
        if arc is None:
            raise Ba2Error(f"{name} is in none of the archives")
        return arc.read(name)

    def extract(self, name, dest_root):
        """Write name under dest_root keeping its folders. Returns the written path."""
        data = self.read(name)
        out = os.path.join(dest_root, *norm(name).split("/"))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        write_whole(out, data)
        return out
