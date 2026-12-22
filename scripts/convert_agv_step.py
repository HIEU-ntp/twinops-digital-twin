#!/usr/bin/env freecadcmd
"""Convert the myAGV STEP model to a web-ready STL.

Usage:
  freecadcmd scripts/convert_agv_step.py [input.stp] [output.stl]

Defaults:
  input  AGV2023_3d_240328.stp (repo root)
  output frontend/public/robot/meshes/myagv_2023.stl

Creo exports are typically millimetres; the mesh is scaled to metres so it
matches the myCobot URDF (ROS-style, metres).
"""

from __future__ import annotations

import os
import sys

import FreeCAD as App
import Import
import Mesh
import MeshPart
import Part

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_INPUT = os.path.join(REPO_ROOT, "AGV2023_3d_240328.stp")
DEFAULT_OUTPUT = os.path.join(
    REPO_ROOT, "frontend", "public", "robot", "meshes", "myagv_2023.stl"
)

# Target size for the myAGV chassis longest axis (metres).
TARGET_LONG_AXIS_M = 0.40
LINEAR_DEFLECTION = 0.8
ANGULAR_DEFLECTION = 0.6
# Ignore shapes smaller than this volume (unit^3) — bolts, cosmetics, etc.
MIN_SHAPE_VOLUME = 1.0


def _args() -> tuple[str, str]:
    paths = [a for a in sys.argv[1:] if not a.endswith(".py")]
    input_path = paths[0] if len(paths) > 0 else DEFAULT_INPUT
    output_path = paths[1] if len(paths) > 1 else DEFAULT_OUTPUT
    return input_path, output_path


def _collect_shapes(doc) -> list:
    shapes = []
    for obj in doc.Objects:
        shape = getattr(obj, "Shape", None)
        if shape is None or shape.isNull():
            continue
        try:
            volume = float(shape.Volume)
            area = float(shape.Area)
        except Exception:
            continue
        if volume < MIN_SHAPE_VOLUME and area < MIN_SHAPE_VOLUME:
            continue
        # Prefer solids; fall back to shells with real area.
        if volume > 0 or area > 0:
            shapes.append(shape)
    return shapes


def _long_axis(bbox) -> float:
    return max(float(bbox.XLength), float(bbox.YLength), float(bbox.ZLength))


def _scale_shape(shape, factor: float):
    if abs(factor - 1.0) < 1e-9:
        return shape
    matrix = App.Matrix()
    matrix.A11 = factor
    matrix.A22 = factor
    matrix.A33 = factor
    return shape.transformGeometry(matrix)


def main() -> None:
    input_path, output_path = _args()
    if not os.path.isfile(input_path):
        raise SystemExit(f"STEP file not found: {input_path}")

    doc = App.newDocument("agv_convert")
    Import.insert(input_path, doc.Name)
    doc.recompute()

    shapes = _collect_shapes(doc)
    if not shapes:
        raise SystemExit("No usable shapes found in STEP file.")

    compound = Part.makeCompound(shapes)
    bbox = compound.BoundBox
    long_axis = _long_axis(bbox)
    if long_axis <= 0 or long_axis != long_axis:  # empty or NaN
        raise SystemExit("Invalid bounding box from STEP geometry.")

    print(f"source_long_axis={long_axis:.4f} shapes={len(shapes)}")

    # Creo/mm assemblies land around hundreds of mm; convert to metres.
    if long_axis > 5.0:
        factor = TARGET_LONG_AXIS_M / long_axis
        compound = _scale_shape(compound, factor)
        bbox = compound.BoundBox
        long_axis = _long_axis(bbox)
        print(f"scaled_by={factor:.6f} new_long_axis={long_axis:.4f}")
    elif long_axis < 0.05:
        # Already looks like metres but too small — scale up to target.
        factor = TARGET_LONG_AXIS_M / long_axis
        compound = _scale_shape(compound, factor)
        bbox = compound.BoundBox
        long_axis = _long_axis(bbox)
        print(f"scaled_up_by={factor:.6f} new_long_axis={long_axis:.4f}")

    mesh = MeshPart.meshFromShape(
        Shape=compound,
        LinearDeflection=LINEAR_DEFLECTION,
        AngularDeflection=ANGULAR_DEFLECTION,
        Relative=False,
    )
    try:
        mesh.removeDuplicatedPoints()
    except Exception:
        pass

    out_dir = os.path.dirname(output_path)
    os.makedirs(out_dir, exist_ok=True)
    mesh.write(output_path)

    print(f"input:   {input_path}")
    print(f"output:  {output_path}")
    print(f"facets:  {mesh.CountFacets}")
    print(f"points:  {mesh.CountPoints}")
    print(
        "size_m:  "
        f"{bbox.XLength:.3f} x {bbox.YLength:.3f} x {bbox.ZLength:.3f}"
    )
    App.closeDocument(doc.Name)


main()
