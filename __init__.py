bl_info = {
    "name": "Real Snow 5",
    "author": "Dizhuen",
    "version": (1, 0, 0),
    "blender": (5, 0, 0),
    "location": "View3D > Sidebar > Real Snow 5",
    "description": "Organic Metaball + 3D FBM snow generator calibrated for Blender 5.x and Godot 4.x GL Compatibility",
    "category": "Object",
}

import bpy
from bpy.props import FloatProperty, FloatVectorProperty, IntProperty
from . import snow_generator


class REALSNOW5_Props(bpy.types.PropertyGroup):
    coverage: FloatProperty(name="Coverage", default=0.62, min=0.05, max=1.0)
    thickness: FloatProperty(name="Thickness (m)", default=0.18, min=0.03, max=0.8)
    sample_spacing: FloatProperty(name="Sample Spacing (m)", default=0.40, min=0.10, max=1.5)
    voxel_size: FloatProperty(name="Resolution (m)", default=0.13, min=0.04, max=0.4)
    min_normal_z: FloatProperty(name="Min Upward Normal", default=0.35, min=0.0, max=0.95)
    smooth_iters: IntProperty(name="Smooth Iterations", default=7, min=0, max=20)
    decimate_ratio: FloatProperty(name="Decimate Ratio", default=0.45, min=0.08, max=1.0)
    seed: IntProperty(name="Seed", default=2026)
    wind_dir: FloatVectorProperty(name="Wind Direction", default=(0.30, -0.90, 0.0), size=3)


class REALSNOW5_OT_generate(bpy.types.Operator):
    bl_idname = "realsnow5.generate"
    bl_label = "Generate Snow"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if not obj or obj.type != "MESH":
            self.report({"WARNING"}, "Select a mesh object first.")
            return {"CANCELLED"}
        p = context.scene.real_snow_5
        res = snow_generator.generate_snow_on_object(
            obj,
            name=f"{obj.name}_snow",
            coverage=p.coverage,
            min_normal_z=p.min_normal_z,
            sample_spacing=p.sample_spacing,
            thickness=p.thickness,
            wind_dir=tuple(p.wind_dir),
            voxel_size=p.voxel_size,
            smooth_iters=p.smooth_iters,
            seed=p.seed,
            decimate_ratio=p.decimate_ratio,
        )
        if res is None:
            self.report({"WARNING"}, "No upward-facing surfaces matched threshold.")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Generated {len(res.data.polygons)} snow polygons.")
        return {"FINISHED"}


class REALSNOW5_PT_panel(bpy.types.Panel):
    bl_label = "Real Snow 5"
    bl_idname = "REALSNOW5_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Real Snow 5"

    def draw(self, context):
        layout = self.layout
        p = context.scene.real_snow_5
        layout.prop(p, "coverage")
        layout.prop(p, "thickness")
        layout.prop(p, "sample_spacing")
        layout.prop(p, "voxel_size")
        layout.prop(p, "min_normal_z")
        layout.prop(p, "smooth_iters")
        layout.prop(p, "decimate_ratio")
        layout.prop(p, "wind_dir")
        layout.prop(p, "seed")
        layout.operator("realsnow5.generate", icon="FREEZE")


_CLASSES = (REALSNOW5_Props, REALSNOW5_OT_generate, REALSNOW5_PT_panel)


def register():
    for c in _CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.real_snow_5 = bpy.props.PointerProperty(type=REALSNOW5_Props)


def unregister():
    del bpy.types.Scene.real_snow_5
    for c in reversed(_CLASSES):
        bpy.utils.unregister_class(c)
