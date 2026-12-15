"""Fail if an appearance pass changes geometry in a static Walkframe GLB."""

import argparse
import hashlib
import json
import struct
from pathlib import Path

import numpy as np


def fingerprint(path):
    raw = Path(path).read_bytes()
    if len(raw) < 28 or struct.unpack_from("<4sII", raw) != (b"glTF", 2, len(raw)):
        raise ValueError("Expected a GLB 2.0 export")
    length, kind = struct.unpack_from("<I4s", raw, 12)
    start = length + 28
    if kind != b"JSON" or start > len(raw):
        raise ValueError("Missing JSON chunk")
    spec = json.loads(raw[20:start - 8])
    data = memoryview(raw)[start:]
    if struct.unpack_from("<I4s", raw, start - 8) != (len(data), b"BIN\0"):
        raise ValueError("Expected one embedded binary chunk")
    if any(spec.get(k) for k in ("skins", "animations", "extensionsRequired")):
        raise ValueError("Use static uncompressed Walkframe exports")
    digest = hashlib.sha256()

    def record(value):
        digest.update(json.dumps(value, sort_keys=True, allow_nan=False).encode() + b"\n")

    def attribute(name, index):
        accessor = spec["accessors"][index]
        view = spec["bufferViews"][accessor["bufferView"]]
        if view.get("buffer", 0) or "sparse" in accessor or "extensions" in view:
            raise ValueError("Unsupported accessor")
        dtype = np.dtype({5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[accessor["componentType"]])
        dim = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[accessor["type"]]
        n = accessor["count"]
        stride = view.get("byteStride", dim * dtype.itemsize)
        offset = accessor.get("byteOffset", 0)
        base = view.get("byteOffset", 0)
        if (min(offset, base) < 0 or n < 1 or stride < dim * dtype.itemsize
                or offset + (n - 1) * stride + dim * dtype.itemsize > view["byteLength"]):
            raise ValueError("Invalid attribute bounds")
        values = np.ndarray((n, dim), dtype, data, base + offset, (stride, dtype.itemsize))
        record([name, n, dim, dtype.str, accessor.get("normalized", False)])
        digest.update(values.tobytes())

    record([spec.get("scene"), [s.get("nodes", []) for s in spec["scenes"]]])
    for node in spec["nodes"]:
        if node.get("extensions"):
            raise ValueError("Unsupported node extension")
        keys = ("children", "mesh", "matrix", "rotation", "translation", "scale")
        record({k: node[k] for k in keys if k in node})
    for i, mesh in enumerate(spec["meshes"]):
        for j, part in enumerate(mesh["primitives"]):
            if "targets" in part or "extensions" in part:
                raise ValueError("Unsupported primitive")
            record([i, j, part.get("mode", 4)])
            attributes = part["attributes"]
            attribute("POSITION", attributes["POSITION"])
            for key in sorted(attributes):
                if key in ("NORMAL", "TANGENT") or key.startswith("TEXCOORD_"):
                    attribute(key, attributes[key])
            if "indices" in part:
                attribute("indices", part["indices"])
    return digest.hexdigest()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("candidate", type=Path)
    args = cli.parse_args()
    if fingerprint(args.baseline) != fingerprint(args.candidate):
        cli.exit(1, "Geometry changed. Inspect the two exports.\n")
    print("Geometry matches.")
