# blender-real-snow-5

Organic Metaball + 3D FBM wind-blown snow add-on & headless Python module for **Blender 5.x** (replacement for the abandoned `Real Snow` add-on that stopped at Blender 4.2/4.3).

## Features
- **True Metaball fusion → Mesh + Smooth + Decimate** (no rectangular snow boxes, oval pancake discs, or polka-dot spheres).
- **Per-sample 3D FBM wind-drift noise mask** biased by world-space upward normal and wind direction.
- **Cool-shadow PBR snow shader** calibrated for Cycles baking and **Godot 4.x GL Compatibility (ACES)** (`#DDE7F1` top cap to prevent flat white blowout, `#8EA8C4` AO shadow tint, `0.38–0.78` crystalline roughness variation, 2-stage bump).
- Works both interactively (**3D View → Sidebar → Real Snow 5**) and **headlessly** in CI build scripts.

## Headless Python Usage
```python
import snow_generator

snow_obj = snow_generator.generate_snow_on_object(
    target_obj,
    name="roof_snow",
    coverage=0.62,
    min_normal_z=0.35,
    sample_spacing=0.40,
    thickness=0.18,
    wind_dir=(0.30, -0.90, 0.0),
    voxel_size=0.13,
    smooth_iters=7,
    seed=2026,
    decimate_ratio=0.45,
)
```

## License
MIT
