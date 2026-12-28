"""BlenderBridge smoke test: low-poly cube + sphere, sun, camera, one PNG.

Run through the bridge (output dir arrives after `--`) or directly:
  Blender --background --factory-startup --python test_scene.py -- /tmp/out
"""
import math
import os
import sys

import bpy

out_dir = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "/tmp"
os.makedirs(out_dir, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def material(name, rgb):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.8
    return mat


# Ground
bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, 0))
bpy.context.object.data.materials.append(material("ground", (0.92, 0.87, 0.78)))

# Faceted cube (flat shading reads low-poly)
bpy.ops.mesh.primitive_cube_add(size=1.6, location=(-1.1, 0, 0.8),
                                rotation=(0, 0, math.radians(24)))
cube = bpy.context.object
cube.data.materials.append(material("cube", (0.85, 0.25, 0.2)))
for poly in cube.data.polygons:
    poly.use_smooth = False

# Low-segment sphere = faceted ball
bpy.ops.mesh.primitive_uv_sphere_add(segments=10, ring_count=7, radius=0.85,
                                     location=(1.15, 0.2, 0.85))
ball = bpy.context.object
ball.data.materials.append(material("ball", (0.15, 0.45, 0.75)))
for poly in ball.data.polygons:
    poly.use_smooth = False

# Sun + camera
bpy.ops.object.light_add(type="SUN", location=(4, -3, 7),
                         rotation=(math.radians(50), 0, math.radians(35)))
bpy.context.object.data.energy = 4.0
bpy.ops.object.camera_add(location=(0, -8.5, 3.4),
                          rotation=(math.radians(72), 0, 0))
scene.camera = bpy.context.object

scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x = 1080
scene.render.resolution_y = 1080
scene.render.filepath = os.path.join(out_dir, "test_render.png")

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "test_scene.blend"))
bpy.ops.render.render(write_still=True)
print("BLENDER_BRIDGE_TEST_OK")
