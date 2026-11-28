"""Generate sculpted PBR .glb 3D assets for the bigBangEnv Living Observatory.

Run with:
    /opt/homebrew/bin/blender --background --python scripts/build_blender_assets.py
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

OUT_DIR = Path(__file__).resolve().parent.parent / "src" / "bigbang" / "web" / "assets"


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_material(
    name: str,
    base_color: tuple[float, float, float, float],
    *,
    metallic: float = 0.1,
    roughness: float = 0.45,
    emission_color: tuple[float, float, float, float] | None = None,
    emission_strength: float = 0.0,
    alpha: float = 1.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = mat.node_tree.nodes.new(type="ShaderNodeBsdfPrincipled")

    bsdf.inputs["Base Color"].default_value = base_color
    if "Metallic" in bsdf.inputs:
        bsdf.inputs["Metallic"].default_value = metallic
    if "Roughness" in bsdf.inputs:
        bsdf.inputs["Roughness"].default_value = roughness
    if alpha < 1.0 and "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"

    if emission_color is not None and emission_strength > 0.0:
        em_in = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
        if em_in is not None:
            em_in.default_value = emission_color
        str_in = bsdf.inputs.get("Emission Strength")
        if str_in is not None:
            str_in.default_value = emission_strength

    return mat


def set_smooth(obj: bpy.types.Object, smooth: bool = True) -> None:
    if obj.type != "MESH":
        return
    mesh = obj.data
    if len(mesh.polygons):
        mesh.polygons.foreach_set("use_smooth", [smooth] * len(mesh.polygons))
    mesh.update()


def add_mesh_obj(
    name: str,
    bm: bmesh.types.BMesh,
    mat: bpy.types.Material,
    *,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
    parent: bpy.types.Object | None = None,
    smooth: bool = True,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    set_smooth(obj, smooth)
    obj.location = location
    obj.rotation_euler = rotation
    if parent is not None:
        obj.parent = parent
    return obj


def bm_uv_sphere(rx: float, ry: float, rz: float, u_seg: int = 16, v_ring: int = 12, offset: tuple[float, float, float] = (0, 0, 0)) -> bmesh.types.BMesh:
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u_seg, v_segments=v_ring, radius=1.0)
    bmesh.ops.scale(bm, vec=(rx, ry, rz), verts=bm.verts)
    if any(offset):
        bmesh.ops.translate(bm, vec=offset, verts=bm.verts)
    return bm


def bm_cylinder(r_bot: float, r_top: float, depth: float, segs: int = 16, offset: tuple[float, float, float] = (0, 0, 0)) -> bmesh.types.BMesh:
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r_bot, radius2=r_top, depth=depth)
    if any(offset):
        bmesh.ops.translate(bm, vec=offset, verts=bm.verts)
    return bm


def bm_box(sx: float, sy: float, sz: float, offset: tuple[float, float, float] = (0, 0, 0), bevel_width: float = 0.0) -> bmesh.types.BMesh:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)
    if bevel_width > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel_width, segments=2, affect="EDGES")
    if any(offset):
        bmesh.ops.translate(bm, vec=offset, verts=bm.verts)
    return bm


def bm_torus(major_r: float, minor_r: float, major_seg: int = 32, minor_seg: int = 10, offset: tuple[float, float, float] = (0, 0, 0)) -> bmesh.types.BMesh:
    bm = bmesh.new()
    verts_grid = []
    for i in range(major_seg):
        theta = (2.0 * math.pi * i) / major_seg
        ct, st = math.cos(theta), math.sin(theta)
        ring = []
        for j in range(minor_seg):
            phi = (2.0 * math.pi * j) / minor_seg
            cp, sp = math.cos(phi), math.sin(phi)
            r = major_r + minor_r * cp
            x = r * ct + offset[0]
            y = r * st + offset[1]
            z = minor_r * sp + offset[2]
            ring.append(bm.verts.new((x, y, z)))
        verts_grid.append(ring)

    for i in range(major_seg):
        ni = (i + 1) % major_seg
        for j in range(minor_seg):
            nj = (j + 1) % minor_seg
            bm.faces.new((
                verts_grid[i][j],
                verts_grid[ni][j],
                verts_grid[ni][nj],
                verts_grid[i][nj],
            ))
    return bm


def export_glb(filename: str) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / filename
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_apply=True,
    )
    return out_path


# ---------------------------------------------------------------------------
# 1. Floating Sanctuary Land Island (land_island.glb)
# ---------------------------------------------------------------------------
def build_land_island() -> Path:
    reset_scene()
    m_cliff = make_material("CliffStone", (0.06, 0.09, 0.20, 1.0), metallic=0.18, roughness=0.78)
    m_plaza = make_material("PlazaStone", (0.10, 0.16, 0.31, 1.0), metallic=0.22, roughness=0.45)
    m_inner = make_material("InnerPlaza", (0.14, 0.22, 0.39, 1.0), metallic=0.28, roughness=0.35)
    m_rim = make_material(
        "EnergyRim",
        (0.31, 0.89, 0.76, 1.0),
        metallic=0.3,
        roughness=0.22,
        emission_color=(0.31, 0.89, 0.76, 1.0),
        emission_strength=1.9,
    )
    m_crystal = make_material(
        "EdgeCrystal",
        (0.38, 0.85, 0.96, 1.0),
        metallic=0.2,
        roughness=0.16,
        emission_color=(0.38, 0.85, 0.96, 1.0),
        emission_strength=1.6,
    )

    # Faceted under-cliff tapering downward
    bm_cliff = bm_cylinder(0.28, 0.95, 0.56, segs=8, offset=(0, 0, -0.34))
    for v in bm_cliff.verts:
        if v.co.z < -0.1:
            jitter = 1.0 + 0.09 * math.sin(v.co.x * 9.0 + v.co.y * 7.0)
            v.co.x *= jitter
            v.co.y *= jitter
    add_mesh_obj("CliffBase", bm_cliff, m_cliff, smooth=False)

    # Stepped octagonal plaza
    add_mesh_obj("TerracePlaza", bm_cylinder(1.0, 0.96, 0.12, segs=8, offset=(0, 0, -0.06)), m_plaza, smooth=False)
    add_mesh_obj("PlazaRing", bm_cylinder(0.68, 0.66, 0.04, segs=16, offset=(0, 0, 0.01)), m_inner, smooth=True)
    add_mesh_obj("EnergyRim", bm_torus(0.95, 0.032, major_seg=24, minor_seg=8, offset=(0, 0, 0.015)), m_rim, smooth=True)

    # 6 perimeter crystals
    for i in range(6):
        ang = (i / 6.0) * math.pi * 2.0 + 0.3
        cx = math.cos(ang) * 0.88
        cy = math.sin(ang) * 0.88
        bm_c = bm_cylinder(0.055, 0.004, 0.19, segs=5, offset=(0, 0, 0.09))
        add_mesh_obj(
            f"EdgeCrystal{i}",
            bm_c,
            m_crystal,
            location=(cx, cy, 0.0),
            rotation=(0.15 * math.sin(ang), -0.15 * math.cos(ang), ang),
            smooth=False,
        )

    return export_glb("land_island.glb")


# ---------------------------------------------------------------------------
# 2. Cozy Sanctuary Home / Lodge (cozy_home.glb)
# ---------------------------------------------------------------------------
def build_cozy_home() -> Path:
    reset_scene()
    m_base = make_material("HomePlinth", (0.14, 0.19, 0.34, 1.0), metallic=0.18, roughness=0.68)
    m_wall = make_material("HomeWalls", (0.18, 0.24, 0.42, 1.0), metallic=0.12, roughness=0.52)
    m_roof = make_material("HomeRoof", (0.37, 0.30, 0.62, 1.0), metallic=0.22, roughness=0.38)
    m_trim = make_material(
        "HomeTrim",
        (0.96, 0.77, 0.43, 1.0),
        metallic=0.55,
        roughness=0.28,
        emission_color=(0.96, 0.77, 0.43, 1.0),
        emission_strength=0.9,
    )
    m_glow = make_material(
        "HearthGlow",
        (1.0, 0.88, 0.64, 1.0),
        metallic=0.05,
        roughness=0.15,
        emission_color=(1.0, 0.84, 0.52, 1.0),
        emission_strength=2.8,
    )

    add_mesh_obj("Foundation", bm_cylinder(0.52, 0.48, 0.12, segs=8, offset=(0, 0, 0.06)), m_base, smooth=False)
    add_mesh_obj("CottageWalls", bm_cylinder(0.42, 0.39, 0.44, segs=8, offset=(0, 0, 0.34)), m_wall, smooth=False)
    add_mesh_obj("RoofTrim", bm_torus(0.43, 0.028, major_seg=24, minor_seg=8, offset=(0, 0, 0.56)), m_trim, smooth=True)

    # Domed cottage roof
    bm_r = bm_uv_sphere(0.49, 0.49, 0.36, u_seg=16, v_ring=10, offset=(0, 0, 0.54))
    for v in bm_r.verts:
        if v.co.z < 0.54:
            v.co.z = 0.54
    add_mesh_obj("DomedRoof", bm_r, m_roof, smooth=True)

    # Warm arched doorway facing +Y (front in Three.js)
    add_mesh_obj("ArchedDoor", bm_box(0.16, 0.08, 0.25, offset=(0, -0.39, 0.23), bevel_width=0.025), m_glow, smooth=True)
    add_mesh_obj("WindowL", bm_box(0.11, 0.06, 0.11, offset=(-0.26, -0.31, 0.35), bevel_width=0.015), m_glow, smooth=True)
    add_mesh_obj("WindowR", bm_box(0.11, 0.06, 0.11, offset=(0.26, -0.31, 0.35), bevel_width=0.015), m_glow, smooth=True)

    # Chimney + crystal ember
    add_mesh_obj("Chimney", bm_cylinder(0.065, 0.055, 0.24, segs=8, offset=(0.22, 0.14, 0.78)), m_base, smooth=False)
    add_mesh_obj("ChimneyCrystal", bm_uv_sphere(0.055, 0.055, 0.08, u_seg=8, v_ring=6, offset=(0.22, 0.14, 0.93)), m_glow, smooth=False)

    # Cozy lantern post
    add_mesh_obj("LanternPost", bm_cylinder(0.02, 0.016, 0.34, segs=8, offset=(-0.34, -0.44, 0.20)), m_trim, smooth=True)
    add_mesh_obj("LanternOrb", bm_uv_sphere(0.045, 0.045, 0.045, u_seg=10, v_ring=8, offset=(-0.34, -0.44, 0.39)), m_glow, smooth=True)

    return export_glb("cozy_home.glb")


# ---------------------------------------------------------------------------
# 3. Carved Rune Portal Door (rune_door.glb)
# ---------------------------------------------------------------------------
def build_rune_door() -> Path:
    reset_scene()
    m_stone = make_material("ArchStone", (0.14, 0.20, 0.36, 1.0), metallic=0.25, roughness=0.44)
    m_keystone = make_material(
        "KeystoneGlow",
        (0.96, 0.77, 0.43, 1.0),
        metallic=0.35,
        roughness=0.2,
        emission_color=(0.96, 0.77, 0.43, 1.0),
        emission_strength=2.2,
    )
    m_portal = make_material(
        "PortalMembrane",
        (0.31, 0.89, 0.76, 1.0),
        metallic=0.1,
        roughness=0.12,
        emission_color=(0.31, 0.89, 0.76, 1.0),
        emission_strength=1.8,
        alpha=0.55,
    )
    m_lattice = make_material(
        "LatticeBars",
        (0.98, 0.54, 0.44, 1.0),
        metallic=0.2,
        roughness=0.2,
        emission_color=(0.98, 0.54, 0.44, 1.0),
        emission_strength=2.1,
    )

    add_mesh_obj("Threshold", bm_box(0.86, 0.26, 0.08, offset=(0, 0, 0.04), bevel_width=0.02), m_stone, smooth=False)
    add_mesh_obj("PillarL", bm_box(0.14, 0.18, 0.72, offset=(-0.33, 0, 0.40), bevel_width=0.025), m_stone, smooth=True)
    add_mesh_obj("PillarR", bm_box(0.14, 0.18, 0.72, offset=(0.33, 0, 0.40), bevel_width=0.025), m_stone, smooth=True)

    # Curved upper arch
    bm_arch = bmesh.new()
    segs = 14
    for i in range(segs):
        a0 = (i / segs) * math.pi
        a1 = ((i + 1) / segs) * math.pi
        am = 0.5 * (a0 + a1)
        bm_seg = bm_box(0.12, 0.16, 0.12, bevel_width=0.015)
        bmesh.ops.rotate(bm_seg, matrix=Matrix.Rotation(-am + math.pi * 0.5, 3, "Y"), verts=bm_seg.verts)
        bmesh.ops.translate(bm_seg, vec=(math.cos(am) * 0.33, 0, 0.74 + math.sin(am) * 0.30), verts=bm_seg.verts)
        for v in bm_seg.verts:
            bm_arch.verts.new(v.co)
        bm_seg.free()
    # Cleaner torus-arc arch mesh
    bm_arch.free()
    bm_arch2 = bmesh.new()
    for i in range(15):
        ang = (i / 14.0) * math.pi
        cx, cz = math.cos(ang) * 0.33, 0.73 + math.sin(ang) * 0.29
        bm_s = bm_box(0.11, 0.17, 0.13, bevel_width=0.015)
        bmesh.ops.rotate(bm_s, matrix=Matrix.Rotation(ang - math.pi * 0.5, 3, "Y"), verts=bm_s.verts)
        bmesh.ops.translate(bm_s, vec=(cx, 0, cz), verts=bm_s.verts)
        tmp = bpy.data.meshes.new("_tmp_arch")
        bm_s.to_mesh(tmp)
        bm_arch2.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
        bm_s.free()
    add_mesh_obj("ArchCrown", bm_arch2, m_stone, smooth=True)

    add_mesh_obj("Keystone", bm_uv_sphere(0.08, 0.10, 0.09, u_seg=10, v_ring=8, offset=(0, 0, 1.04)), m_keystone, smooth=False)
    add_mesh_obj("PortalMembrane", bm_cylinder(0.28, 0.28, 0.03, segs=20, offset=(0, 0, 0.46)), m_portal, rotation=(math.pi * 0.5, 0, 0), smooth=True)

    # Guarded lattice bars (3 crossing bars)
    bm_lat = bmesh.new()
    for z_off, ang in [(0.34, 0.35), (0.50, -0.35), (0.66, 0.25)]:
        bm_bar = bm_cylinder(0.018, 0.018, 0.58, segs=8)
        bmesh.ops.rotate(bm_bar, matrix=Matrix.Rotation(math.pi * 0.5 + ang, 3, "Y"), verts=bm_bar.verts)
        bmesh.ops.translate(bm_bar, vec=(0, 0, z_off), verts=bm_bar.verts)
        tmp = bpy.data.meshes.new("_tmp_bar")
        bm_bar.to_mesh(tmp)
        bm_lat.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
        bm_bar.free()
    add_mesh_obj("LatticeBars", bm_lat, m_lattice, smooth=True)

    return export_glb("rune_door.glb")


# ---------------------------------------------------------------------------
# 4. Starlight Playground Arena (playground_arena.glb)
# ---------------------------------------------------------------------------
def build_playground_arena() -> Path:
    reset_scene()
    m_stage = make_material("ArenaStage", (0.11, 0.11, 0.28, 1.0), metallic=0.25, roughness=0.38)
    m_gold = make_material(
        "ArenaGold",
        (0.96, 0.77, 0.43, 1.0),
        metallic=0.65,
        roughness=0.24,
        emission_color=(0.96, 0.77, 0.43, 1.0),
        emission_strength=1.1,
    )
    m_violet = make_material(
        "ArenaBeacon",
        (0.65, 0.55, 0.98, 1.0),
        metallic=0.2,
        roughness=0.18,
        emission_color=(0.65, 0.55, 0.98, 1.0),
        emission_strength=2.2,
    )
    m_silver = make_material("PodiumSilver", (0.76, 0.85, 0.96, 1.0), metallic=0.55, roughness=0.25)
    m_bronze = make_material("PodiumBronze", (0.80, 0.54, 0.36, 1.0), metallic=0.55, roughness=0.30)

    add_mesh_obj("ArenaRingOuter", bm_cylinder(1.0, 0.96, 0.08, segs=24, offset=(0, 0, 0.04)), m_stage, smooth=True)
    add_mesh_obj("ArenaRingMid", bm_torus(0.76, 0.025, major_seg=28, minor_seg=8, offset=(0, 0, 0.09)), m_gold, smooth=True)
    add_mesh_obj("ArenaCenter", bm_cylinder(0.45, 0.44, 0.04, segs=24, offset=(0, 0, 0.09)), m_stage, smooth=True)

    for i in range(4):
        ang = (i * math.pi) / 2.0 + math.pi * 0.25
        px, py = math.cos(ang) * 0.90, math.sin(ang) * 0.90
        add_mesh_obj(f"BeaconPillar{i}", bm_cylinder(0.05, 0.035, 0.38, segs=8, offset=(px, py, 0.24)), m_stage, smooth=False)
        add_mesh_obj(f"BeaconCrystal{i}", bm_uv_sphere(0.055, 0.055, 0.085, u_seg=8, v_ring=6, offset=(px, py, 0.50)), m_violet, smooth=False)

    # 3-tier Podium at center
    add_mesh_obj("Podium1", bm_cylinder(0.11, 0.10, 0.16, segs=8, offset=(0, 0, 0.18)), m_gold, smooth=False)
    add_mesh_obj("Podium2", bm_cylinder(0.09, 0.085, 0.11, segs=8, offset=(-0.18, 0, 0.15)), m_silver, smooth=False)
    add_mesh_obj("Podium3", bm_cylinder(0.09, 0.085, 0.08, segs=8, offset=(0.18, 0, 0.13)), m_bronze, smooth=False)

    return export_glb("playground_arena.glb")


# ---------------------------------------------------------------------------
# 5. Articulated Living Organism Rig (being_rig.glb)
# ---------------------------------------------------------------------------
def build_being_rig() -> Path:
    reset_scene()
    m_body = make_material(
        "BeingAura",
        (0.31, 0.89, 0.76, 1.0),
        metallic=0.18,
        roughness=0.28,
        emission_color=(0.31, 0.89, 0.76, 1.0),
        emission_strength=0.65,
    )
    m_core = make_material(
        "BellyCoreMat",
        (1.0, 0.92, 0.72, 1.0),
        metallic=0.1,
        roughness=0.18,
        emission_color=(1.0, 0.86, 0.52, 1.0),
        emission_strength=2.0,
    )
    m_limb = make_material("BeingLimb", (0.38, 0.85, 0.96, 1.0), metallic=0.22, roughness=0.32)
    m_head = make_material("BeingHead", (0.12, 0.19, 0.36, 1.0), metallic=0.25, roughness=0.30)
    m_eye = make_material(
        "BeingEye",
        (1.0, 0.88, 0.64, 1.0),
        roughness=0.12,
        emission_color=(1.0, 0.88, 0.64, 1.0),
        emission_strength=2.4,
    )
    m_pupil = make_material("BeingPupil", (0.03, 0.05, 0.12, 1.0), roughness=0.1)
    m_ear = make_material(
        "BeingEar",
        (0.65, 0.55, 0.98, 1.0),
        roughness=0.22,
        emission_color=(0.45, 0.75, 0.98, 1.0),
        emission_strength=1.2,
    )
    m_tongue = make_material(
        "BeingTongue",
        (0.98, 0.54, 0.44, 1.0),
        roughness=0.22,
        emission_color=(0.98, 0.54, 0.44, 1.0),
        emission_strength=1.1,
    )
    m_gold = make_material(
        "CrownGold",
        (1.0, 0.87, 0.60, 1.0),
        metallic=0.5,
        roughness=0.2,
        emission_color=(1.0, 0.85, 0.52, 1.0),
        emission_strength=1.9,
    )

    # Torso root at center of body (hip ~0.26, shoulders ~0.56, neck ~0.66)
    torso = add_mesh_obj("Torso", bm_uv_sphere(0.22, 0.19, 0.24, u_seg=18, v_ring=12, offset=(0, 0, 0.45)), m_body, smooth=True)
    add_mesh_obj("BellyCore", bm_uv_sphere(0.11, 0.11, 0.12, u_seg=14, v_ring=10), m_core, location=(0, -0.11, 0.44), parent=torso, smooth=True)

    # Head pivoted at neck (0, 0, 0.67)
    head = add_mesh_obj("Head", bm_uv_sphere(0.17, 0.16, 0.16, u_seg=18, v_ring=12, offset=(0, 0, 0.11)), m_head, location=(0, 0, 0.67), parent=torso, smooth=True)

    # Eyes + Pupils facing -Y in Blender (+Z in Three.js)
    for side, sname in [(-1, "L"), (1, "R")]:
        eye = add_mesh_obj(
            f"Eye{sname}",
            bm_uv_sphere(0.036, 0.028, 0.036, u_seg=12, v_ring=8),
            m_eye,
            location=(side * 0.068, -0.145, 0.125),
            parent=head,
            smooth=True,
        )
        add_mesh_obj(
            f"Pupil{sname}",
            bm_uv_sphere(0.017, 0.015, 0.017, u_seg=10, v_ring=6),
            m_pupil,
            location=(0, -0.024, 0),
            parent=eye,
            smooth=True,
        )
        # Ears pivoted at sides of head
        add_mesh_obj(
            f"Ear{sname}",
            bm_cylinder(0.028, 0.012, 0.16, segs=10, offset=(0, 0, 0.08)),
            m_ear,
            location=(side * 0.14, 0.0, 0.17),
            rotation=(0.0, side * 0.45, 0.0),
            parent=head,
            smooth=True,
        )

    # Mouth & Tongue on head
    mouth = add_mesh_obj("Mouth", bm_uv_sphere(0.048, 0.025, 0.022, u_seg=12, v_ring=8), m_head, location=(0, -0.15, 0.055), parent=head, smooth=True)
    add_mesh_obj("Tongue", bm_uv_sphere(0.028, 0.022, 0.016, u_seg=10, v_ring=6), m_tongue, location=(0, -0.014, -0.004), parent=mouth, smooth=True)

    # Crown Halo
    add_mesh_obj("CrownHalo", bm_torus(0.16, 0.016, major_seg=24, minor_seg=8), m_gold, location=(0, 0, 0.34), parent=head, smooth=True)

    # Arms + Hands pivoted at shoulders
    for side, sname in [(-1, "L"), (1, "R")]:
        arm = add_mesh_obj(
            f"Arm{sname}",
            bm_cylinder(0.042, 0.032, 0.22, segs=10, offset=(0, 0, -0.11)),
            m_limb,
            location=(side * 0.23, 0, 0.56),
            rotation=(0, side * 0.28, 0),
            parent=torso,
            smooth=True,
        )
        add_mesh_obj(
            f"Hand{sname}",
            bm_uv_sphere(0.048, 0.045, 0.052, u_seg=12, v_ring=8),
            m_core,
            location=(0, 0, -0.23),
            parent=arm,
            smooth=True,
        )

    # Legs + Feet pivoted at hips (foot sole rests at Z = 0)
    for side, sname in [(-1, "L"), (1, "R")]:
        leg = add_mesh_obj(
            f"Leg{sname}",
            bm_cylinder(0.048, 0.036, 0.23, segs=10, offset=(0, 0, -0.115)),
            m_limb,
            location=(side * 0.095, 0, 0.27),
            parent=torso,
            smooth=True,
        )
        add_mesh_obj(
            f"Foot{sname}",
            bm_uv_sphere(0.052, 0.075, 0.034, u_seg=12, v_ring=8),
            m_body,
            location=(0, -0.02, -0.235),
            parent=leg,
            smooth=True,
        )

    # 5 orbiting organ orbs
    for i in range(5):
        ang = (i * 2.0 * math.pi) / 5.0
        add_mesh_obj(
            f"OrganOrb{i}",
            bm_uv_sphere(0.034, 0.034, 0.034, u_seg=10, v_ring=8),
            m_gold,
            location=(math.cos(ang) * 0.34, math.sin(ang) * 0.34, 0.44),
            parent=torso,
            smooth=True,
        )

    return export_glb("being_rig.glb")


# ---------------------------------------------------------------------------
# 6. Thought / Entity Seed Crystal (seed_crystal.glb)
# ---------------------------------------------------------------------------
def build_seed_crystal() -> Path:
    reset_scene()
    m_gem = make_material(
        "SeedGem",
        (0.96, 0.77, 0.43, 1.0),
        metallic=0.25,
        roughness=0.14,
        emission_color=(0.96, 0.77, 0.43, 1.0),
        emission_strength=2.2,
    )
    m_ring = make_material(
        "SeedRing",
        (0.31, 0.89, 0.76, 1.0),
        metallic=0.4,
        roughness=0.2,
        emission_color=(0.31, 0.89, 0.76, 1.0),
        emission_strength=1.5,
    )

    bm_top = bm_cylinder(0.34, 0.01, 0.52, segs=6, offset=(0, 0, 0.26))
    bm_bot = bm_cylinder(0.01, 0.34, 0.42, segs=6, offset=(0, 0, -0.21))
    tmp = bpy.data.meshes.new("_tmp_bot")
    bm_bot.to_mesh(tmp)
    bm_top.from_mesh(tmp)
    bpy.data.meshes.remove(tmp)
    bm_bot.free()

    add_mesh_obj("CrystalCore", bm_top, m_gem, smooth=False)
    add_mesh_obj("CrystalAuraRing", bm_torus(0.46, 0.022, major_seg=24, minor_seg=8), m_ring, rotation=(0.35, 0.2, 0.0), smooth=True)

    return export_glb("seed_crystal.glb")


def main() -> None:
    generated = [
        build_land_island(),
        build_cozy_home(),
        build_rune_door(),
        build_playground_arena(),
        build_being_rig(),
        build_seed_crystal(),
    ]
    total = 0
    for path in generated:
        size = os.path.getsize(path)
        total += size
        print(f"Generated {path.name}: {size:,} bytes")
    print(f"Total GLB bundle size: {total:,} bytes ({total / 1024:.1f} KiB)")


if __name__ == "__main__":
    main()
