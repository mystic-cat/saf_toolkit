"""Unit tests for ba2, rigbuild and vco (no Blender, no VCO install needed).

Run from the repo root:  python -m unittest discover -s tests
"""
import math
import os
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ba2  # noqa: E402
import rigbuild  # noqa: E402
import vco  # noqa: E402


def write_ba2(path, files, version=2):
    """files: list of (name, data, compress). Writes a GNRL archive."""
    head = struct.calcsize("<4sI4sIQ") + (8 if version == 2 else 0)
    records_at = head
    data_at = records_at + 36 * len(files)
    blobs, records = [], []
    offset = data_at
    for name, data, compress in files:
        blob = zlib.compress(data) if compress else data
        records.append(struct.pack("<I4sIIQIII", 0, b"nif\0", 0, 0, offset,
                                   len(blob) if compress else 0, len(data), 0xBAADF00D))
        blobs.append(blob)
        offset += len(blob)
    names = b"".join(struct.pack("<H", len(n.encode())) + n.encode() for n, _d, _c in files)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<4sI4sIQ", b"BTDX", version, b"GNRL", len(files), offset))
        if version == 2:
            fh.write(b"\0" * 8)
        fh.write(b"".join(records))
        fh.write(b"".join(blobs))
        fh.write(names)


class Ba2Tests(unittest.TestCase):
    def test_read_stored_and_compressed(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.ba2")
            write_ba2(path, [("Meshes\\A\\body.nif", b"stored bytes", False),
                             ("geometries/x/y.mesh", b"packed bytes" * 50, True)])
            arc = ba2.Archive(path)
            self.assertEqual(arc.read("meshes/a/body.nif"), b"stored bytes")
            self.assertEqual(arc.read("GEOMETRIES\\X\\Y.MESH"), b"packed bytes" * 50)
            out = ba2.ArchiveSet([path]).extract("meshes/a/body.nif", d)
            self.assertTrue(out.endswith(os.path.join("meshes", "a", "body.nif")))

    def test_later_archive_wins(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.ba2"), os.path.join(d, "b.ba2")
            write_ba2(a, [("x.nif", b"old", False)])
            write_ba2(b, [("x.nif", b"new", False)])
            self.assertEqual(ba2.ArchiveSet([a, b]).read("x.nif"), b"new")

    def test_rejects_non_archive(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "bad.ba2")
            with open(path, "wb") as fh:
                fh.write(b"NOPE" + b"\0" * 40)
            with self.assertRaises(ba2.Ba2Error):
                ba2.Archive(path)


def node(name, matrix, children=(), scale=1.0):
    return {"name": name, "matrix": matrix, "scale": scale, "children": list(children)}


def translate(x, y, z, rot=None):
    m = [[1.0, 0.0, 0.0, x], [0.0, 1.0, 0.0, y], [0.0, 0.0, 1.0, z], [0.0, 0.0, 0.0, 1.0]]
    if rot is not None:  # rotation about Z by rot radians
        c, s = math.cos(rot), math.sin(rot)
        m[0][0], m[0][1], m[1][0], m[1][1] = c, -s, s, c
    return m


class RigTests(unittest.TestCase):
    def skeleton(self):
        ident = translate(0, 0, 0)
        hand = node("L_Hand", translate(0.5, 0.0, 1.0, rot=math.pi / 2))
        arm = node("L_Forearm", translate(0.2, 0.0, 1.0), [hand])
        com = node("COM", translate(0.0, 0.0, 1.0), [arm])
        return node("HumanExportRoot", ident, [node("Root", ident, [com])])

    def test_layout_matches_template(self):
        g = rigbuild.build_gltf(self.skeleton())
        names = [n["name"] for n in g["nodes"]]
        self.assertEqual(names, ["Root", "COM", "L_Forearm", "L_Hand"])  # wrapper dropped, game names kept
        self.assertAlmostEqual(g["nodes"][0]["rotation"][0], -math.sqrt(0.5))  # Z-up turn on Root
        self.assertEqual(g["skins"][0]["joints"], [1, 2, 3])

    def test_local_transforms(self):
        g = rigbuild.build_gltf(self.skeleton())
        forearm, hand = g["nodes"][2], g["nodes"][3]
        for got, want in zip(forearm["translation"], [0.2, 0.0, 0.0]):
            self.assertAlmostEqual(got, want)
        for got, want in zip(hand["translation"], [0.3, 0.0, 0.0]):
            self.assertAlmostEqual(got, want)
        q = hand["rotation"]  # 90 degrees about Z
        for got, want in zip(q, [0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)]):
            self.assertAlmostEqual(got, want)

    def test_merge_face_bones(self):
        main = self.skeleton()
        extra = self.skeleton()
        com_extra = extra["children"][0]["children"][0]
        com_extra["children"].append(node("faceBone_Jaw", translate(0, 0.1, 1.5), [node("faceBone_JawTip", translate(0, 0.2, 1.5))]))
        com_extra["children"][0]["matrix"] = translate(9, 9, 9)  # a shared bone placed differently
        added = rigbuild.merge_bones(main, extra, "faceBone_")
        self.assertEqual(added, 2)
        names = rigbuild.bone_names(main)
        self.assertIn("faceBone_JawTip", names)
        forearm = rigbuild._find(main, "L_Forearm")
        self.assertEqual(forearm["matrix"][0][3], 0.2)  # main keeps its own transforms

    def test_duplicate_names_refused(self):
        sk = self.skeleton()
        sk["children"][0]["children"].append(node("COM", translate(0, 0, 0)))
        with self.assertRaises(rigbuild.RigError):
            rigbuild.build_gltf(sk)


class VcoTests(unittest.TestCase):
    def test_revert_side_name(self):
        self.assertEqual(vco.revert_side_name("Forearm.L"), "L_Forearm")
        self.assertEqual(vco.revert_side_name("Thigh_Twist1.R"), "R_Thigh_Twist1")
        self.assertEqual(vco.revert_side_name("C_Spine"), "C_Spine")
        self.assertEqual(vco.revert_side_name("L_Vag.L"), "L_Vag")

    def test_mesh_refs(self):
        data = b"xx67314165531414154aeb\\8e2ea14f462964108199\0yy"
        self.assertEqual(vco.mesh_refs(data), ["geometries/67314165531414154aeb/8e2ea14f462964108199.mesh"])

    def test_version_label(self):
        self.assertEqual(vco.version_label("Vitruvian Character Overhaul 3.1.1 18405 3.1.3 2026-11-19T04-52Z LsN5Bvxyh"), "3.1.3")
        self.assertEqual(vco.version_label("Data"), "")

    def test_unpack_from_synthetic_install(self):
        with tempfile.TemporaryDirectory() as d:
            install = os.path.join(d, "vco")
            os.makedirs(os.path.join(install, *vco.SKEL_DIR.split("/"), "female"))
            open(os.path.join(install, vco.ESM), "wb").close()
            for name in ("skeleton.nif", "skeleton_facebones.nif"):
                with open(os.path.join(install, *vco.SKEL_DIR.split("/"), "female", name), "wb") as fh:
                    fh.write(b"skeleton")
            ref = b"aaaaaaaaaaaaaaaaaaaa\\bbbbbbbbbbbbbbbbbbbb"
            head_ref = b"cccccccccccccccccccc\\dddddddddddddddddddd"
            write_ba2(os.path.join(install, "VitruvianCharacterOverhaul - Main01.ba2"), [
                (f"{vco.BODY_DIR}/naked_f.nif", b"nif " + ref, True),
                (f"{vco.HANDS_DIR}/hands_3rd_f.nif", b"hands " + ref, False),
                ("geometries/aaaaaaaaaaaaaaaaaaaa/bbbbbbbbbbbbbbbbbbbb.mesh", b"mesh", True),
            ])
            data = os.path.join(d, "Data")
            os.makedirs(data)
            write_ba2(os.path.join(data, "Starfield - Meshes01.ba2"), [
                (f"{vco.HEAD_DIR}/female/femalehead_facebones.nif", b"head " + head_ref, True),
                ("geometries/cccccccccccccccccccc/dddddddddddddddddddd.mesh", b"old head mesh", False),
            ])
            write_ba2(os.path.join(data, "Starfield - MeshesPatch.ba2"), [
                ("geometries/cccccccccccccccccccc/dddddddddddddddddddd.mesh", b"patched head mesh", False),
            ])
            write_ba2(os.path.join(data, "Starfield - LODMeshes.ba2"), [("x.nif", b"lod", False)])
            self.assertTrue(vco.is_vco_folder(install))
            self.assertEqual(vco.find_game_data(data), data)
            self.assertNotIn("LODMeshes", " ".join(vco.game_archives(data)))
            cache, skel, face, nifs = vco.unpack(install, "VCO_F", os.path.join(d, "cache"), data)
            self.assertTrue(os.path.isfile(skel) and os.path.isfile(face))
            self.assertEqual(len(nifs), 3)
            self.assertTrue(os.path.isfile(os.path.join(cache, "geometries", "aaaaaaaaaaaaaaaaaaaa",
                                                        "bbbbbbbbbbbbbbbbbbbb.mesh")))
            with open(os.path.join(cache, "geometries", "cccccccccccccccccccc", "dddddddddddddddddddd.mesh"), "rb") as fh:
                self.assertEqual(fh.read(), b"patched head mesh")  # the patch archive wins

    def test_missing_install_named(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(vco.VcoError):
                vco.find_vco(d)


if __name__ == "__main__":
    unittest.main()
