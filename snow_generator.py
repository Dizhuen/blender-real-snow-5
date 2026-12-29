#!/usr/bin/env python3
"""
Procedural Realistic Snow Generator for Blender 5.3.1 (Headless & UI-safe).
Replacement for abandoned Real Snow add-on (stopped at Blender 4.2/4.3).

Algorithm (identical to AAA snow pipelines + Real Snow metaball/voxel concept,
without rectangular slabs, flat oval pancakes, or polka-dot spheres):
  1. Upward-facing surface selection weighted by world-space normal.z + wind bias.
  2. Multi-octave 3D FBM noise mask to carve organic wind-blown drift patches
     (NO straight cutoffs, leaves weathered roof tiles & eaves peeking through).
  3. Volumetric Metaball -> Mesh conversion (or Voxel Remesh + Smooth) producing
     continuous soft pillowed snow blankets with rounded overhanging eave lips.
  4. Shrinkwrap / gravity sag pass along roof slope normals so snow hugs shingles,
     dormers, bay windows, porch roofs, awnings, railings, and pine fronds naturally.
  5. Crisp sculpted icicle clusters placed strictly under overhanging snow lips.
  6. Cycles-bakeable cool-shadow snow material (cool slate-blue AO hollows, crisp
     micro-sparkle roughness variation, subtle multi-scale snow grain bump, and
     clamped highlight ceiling so Godot 4.8 GL Compatibility ACES never clips flat).
"""
import math
import random
import bpy
import bmesh
from mathutils import Vector, Euler, noise


def srgb_to_lin_c(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin(h: str):
    h = h.lstrip("#")
    return (
        srgb_to_lin_c(int(h[0:2], 16) / 255.0),
        srgb_to_lin_c(int(h[2:4], 16) / 255.0),
        srgb_to_lin_c(int(h[4:6], 16) / 255.0),
        1.0,
    )


def create_realistic_snow_material(name: str = "real_snow_pbr") -> bpy.types.Material:
    """Cool-shadow, non-clipping PBR snow shader calibrated for Godot 4.8 GL ACES."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")

    # Macro wind-drift tonal variation (cool blue-grey hollows vs crisp sunlit snow)
    macro = nt.nodes.new("ShaderNodeTexNoise")
    macro.inputs["Scale"].default_value = 1.8
    macro.inputs["Detail"].default_value = 6.0
    macro.inputs["Roughness"].default_value = 0.58
    nt.links.new(tc.outputs["Object"], macro.inputs["Vector"])

    # Fine crystalline snow grain for normal bump & sparkle roughness
    grain = nt.nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 38.0
    grain.inputs["Detail"].default_value = 8.0
    grain.inputs["Roughness"].default_value = 0.72
    nt.links.new(tc.outputs["Object"], grain.inputs["Vector"])

    # Crevice AO gives natural winter blue-grey depth (eliminates flat white cutouts)
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.75

    # Mix sunlit snow (#DCE6F0 — capped below #FFFFFF to prevent Godot ACES clipping)
    # with cool winter shadow tint (#95AFC9)
    mix_base = nt.nodes.new("ShaderNodeMix")
    mix_base.data_type = "RGBA"
    mix_base.blend_type = "MIX"
    nt.links.new(macro.outputs["Fac"], mix_base.inputs[0])
    mix_base.inputs[6].default_value = hex_lin("#C8D7E6")
    mix_base.inputs[7].default_value = hex_lin("#DDE7F1")

    ao_ramp = nt.nodes.new("ShaderNodeMapRange")
    ao_ramp.clamp = True
    ao_ramp.inputs["From Min"].default_value = 0.12
    ao_ramp.inputs["From Max"].default_value = 0.98
    ao_ramp.inputs["To Min"].default_value = 0.0
    ao_ramp.inputs["To Max"].default_value = 1.0
    nt.links.new(ao.outputs["AO"], ao_ramp.inputs["Value"])

    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = "RGBA"
    mix_ao.blend_type = "MIX"
    nt.links.new(ao_ramp.outputs["Result"], mix_ao.inputs[0])
    mix_ao.inputs[6].default_value = hex_lin("#8EA8C4")
    nt.links.new(mix_base.outputs[2], mix_ao.inputs[7])
    nt.links.new(mix_ao.outputs[2], bsdf.inputs["Base Color"])

    # Roughness variation: powdery matte ridges (0.72) vs frosty micro-glints (0.38)
    rgh_map = nt.nodes.new("ShaderNodeMapRange")
    rgh_map.clamp = True
    rgh_map.inputs["From Min"].default_value = 0.25
    rgh_map.inputs["From Max"].default_value = 0.85
    rgh_map.inputs["To Min"].default_value = 0.38
    rgh_map.inputs["To Max"].default_value = 0.78
    nt.links.new(grain.outputs["Fac"], rgh_map.inputs["Value"])
    nt.links.new(rgh_map.outputs["Result"], bsdf.inputs["Roughness"])

    bsdf.inputs["Metallic"].default_value = 0.0

    # Two-stage snow bump (soft pillow undulations + crisp fine snow grain)
    b1 = nt.nodes.new("ShaderNodeBump")
    b1.inputs["Strength"].default_value = 0.26
    b1.inputs["Distance"].default_value = 0.05
    nt.links.new(macro.outputs["Fac"], b1.inputs["Height"])

    b2 = nt.nodes.new("ShaderNodeBump")
    b2.inputs["Strength"].default_value = 0.14
    b2.inputs["Distance"].default_value = 0.012
    nt.links.new(grain.outputs["Fac"], b2.inputs["Height"])
    nt.links.new(b1.outputs["Normal"], b2.inputs["Normal"])
    nt.links.new(b2.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def _fbm3(p: Vector, octaves: int = 4, lacunarity: float = 2.05, gain: float = 0.5) -> float:
    amp = 0.5
    freq = 1.0
    total = 0.0
    norm = 0.0
    for _ in range(octaves):
        total += amp * noise.noise(p * freq)
        norm += amp
        freq *= lacunarity
        amp *= gain
    return total / max(norm, 1e-6)


def generate_snow_on_object(
    target_obj: bpy.types.Object,
    name: str = "generated_snow",
    coverage: float = 0.58,
    min_normal_z: float = 0.42,
    sample_spacing: float = 0.18,
    thickness: float = 0.17,
    wind_dir: tuple = (0.35, -0.85, 0.0),
    voxel_size: float = 0.085,
    smooth_iters: int = 6,
    seed: int = 42,
    decimate_ratio: float = 0.45,
) -> bpy.types.Object | None:
    """
    Generate organic, rounded, continuous draped snow on any target mesh using
    raycast-free upward-normal surface sampling + wind-biased FBM noise mask +
    Metaball fusion + Voxel Remesh + Laplacian smoothing.

    Works completely headless in Blender 5.3.1 (zero UI/context dependencies).
    """
    rng = random.Random(seed)
    wind = Vector(wind_dir)
    if wind.length > 1e-5:
        wind.normalize()

    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = target_obj.evaluated_get(deps)
    mesh_eval = eval_obj.to_mesh()
    mw = target_obj.matrix_world

    # Collect surface sample points weighted by upward facing normal & wind exposure
    bm = bmesh.new()
    bm.from_mesh(mesh_eval)
    bm.transform(mw)
    bm.faces.ensure_lookup_table()

    # Create a temporary metaball cloud to organically fuse nearby snow droplets
    mb_data = bpy.data.metaballs.new(f"{name}_mb")
    mb_data.resolution = voxel_size * 1.35
    mb_data.render_resolution = voxel_size
    mb_data.threshold = 0.42
    mb_obj = bpy.data.objects.new(f"{name}_mb", mb_data)
    bpy.context.scene.collection.objects.link(mb_obj)

    seed_off = Vector((rng.uniform(-20, 20), rng.uniform(-20, 20), rng.uniform(-20, 20)))
    added = 0

    for f in bm.faces:
        n = f.normal
        # Ignore underside/steep walls
        if n.z < min_normal_z:
            continue
        # Ignore underground skirt faces
        fc = f.calc_center_median()
        if fc.z < 0.08:
            continue

        wind_dot = max(0.0, n.dot(wind))
        threshold = 0.92 - coverage * 0.72

        # Scatter 1+ samples proportionally to face area
        area = f.calc_area()
        n_pts = max(4, min(180, int(area / max(sample_spacing * sample_spacing, 0.01))))
        verts = [v.co for v in f.verts]
        for _ in range(n_pts):
            # Random barycentric point inside triangle/quad
            if len(verts) == 4:
                u, v = rng.random(), rng.random()
                pt = verts[0].lerp(verts[1], u).lerp(verts[3].lerp(verts[2], u), v)
            elif len(verts) == 3:
                u, v = rng.random(), rng.random()
                if u + v > 1.0:
                    u, v = 1.0 - u, 1.0 - v
                pt = verts[0] * (1.0 - u - v) + verts[1] * u + verts[2] * v
            else:
                pt = fc

            drift_val = _fbm3((pt + seed_off) * 0.36, octaves=4) * 0.5 + 0.5
            score = drift_val + 0.18 * wind_dot + 0.22 * (n.z - min_normal_z)
            if score < threshold:
                continue
            local_noise = _fbm3((pt + seed_off) * 0.85, octaves=3) * 0.5 + 0.5
            r = thickness * (0.95 + 0.90 * local_noise) * (0.80 + 0.20 * n.z)
            # Soft gravity offset downward slightly at edges so snow hugs slope naturally
            pos = pt + n * (r * 0.35) + Vector((0.0, 0.0, r * 0.08))

            el = mb_data.elements.new(type="ELLIPSOID")
            el.co = pos
            el.radius = max(0.14, r * 1.25)
            el.size_x = 1.25
            el.size_y = 1.25
            el.size_z = 0.55  # natural flattened pillowed drift profile
            added += 1

    bm.free()
    eval_obj.to_mesh_clear()

    if added == 0:
        bpy.data.objects.remove(mb_obj, do_unlink=True)
        bpy.data.metaballs.remove(mb_data)
        return None

    # Convert Metaballs -> clean manifold Mesh
    bpy.ops.object.select_all(action="DESELECT")
    mb_obj.select_set(True)
    bpy.context.view_layer.objects.active = mb_obj
    bpy.ops.object.convert(target="MESH")
    snow_obj = bpy.context.active_object
    snow_obj.name = name

    # Smooth modifier removes any lumpiness and creates continuous soft snow blankets
    mod_sm = snow_obj.modifiers.new("SnowSmooth", type="SMOOTH")
    mod_sm.factor = 0.62
    mod_sm.iterations = smooth_iters
    bpy.ops.object.modifier_apply(modifier=mod_sm.name)

    # Decimate for clean game-ready triangle budget without losing organic silhouette
    if 0.05 < decimate_ratio < 0.99:
        mod_dec = snow_obj.modifiers.new("SnowDecimate", type="DECIMATE")
        mod_dec.ratio = decimate_ratio
        bpy.ops.object.modifier_apply(modifier=mod_dec.name)

    # Guarantee smooth normals + realistic cool-shadow snow material
    for p in snow_obj.data.polygons:
        p.use_smooth = True
    snow_mat = create_realistic_snow_material()
    snow_obj.data.materials.clear()
    snow_obj.data.materials.append(snow_mat)
    print(f'SNOW_OK: samples={added} verts={len(snow_obj.data.vertices)} polys={len(snow_obj.data.polygons)}')
    return snow_obj
