---
title: Usage
layout: default
nav_order: 3
permalink: /usage/
---

# Usage
{: .no_toc }

Import options, and how the parts of an EDM model are represented in Blender.
{: .fs-5 .fw-300 }

1. TOC
{:toc}

---

## Importing a model

Choose **File → Import → DCS World EDM (.edm)** and select one or more files.
The default options suit most models.

| Option | Default | Description |
| --- | :---: | --- |
| **DCS Y-up Correction** | On | Rotates the model by +90° around X, from the Y-up axes of DCS to the Z-up axes of Blender. |
| **Wrap in Collection** | On | Places the imported objects in a collection named after the file. |
| **Import Collision Shells** | Off | Imports collision meshes and displays them as wireframes. |
| **Build Armature** | On | Creates one bone for each animated or skinned node. |
| **Import Animations** | On | Creates one action for each DCS argument. Requires **Build Armature**. |
| **Import Lights** | On | Creates point lights from light nodes. |
| **Import Connectors** | On | Creates empties from connectors, such as gun points and pylons. |
| **Extra Texture Folder** | Empty | An additional folder to search for textures. |

## Animation

DCS World moves parts through numbered arguments. The importer creates one
action per argument, named `<model>_arg<number>`, and assigns the one with the
lowest number to the armature.

| Argument value | Frame |
| :---: | :---: |
| -1 | -99 |
| 0 | 1 |
| 1 | 101 |

To preview another argument, select the armature, open the **Action Editor**
and choose the action. To combine several arguments, push their actions down
to separate NLA tracks.

Every action stores its argument number in the `edm_argument` property:

```python
import bpy

for action in bpy.data.actions:
    argument = action.get("edm_argument")
    if argument is not None:
        print(action.name, argument)
```

## Hidden parts

After import, the scene shows what DCS World shows when every argument is 0.

**Levels of detail.** Only the most detailed level is visible. The others are
hidden with the eye icon.

**Visibility arguments.** Parts that an argument switches on and off have
their own action, named `<model>_vis_arg<number>_<node>`, which affects both
the viewport and renders. These parts follow the timeline independently of the
action assigned to the armature. If a part depends on several arguments, the
action with the lowest number is assigned.

To show every part, import with **Import Animations** turned off and press
**Alt+H** in the viewport. Renders use a separate setting, **Show in Renders**
in the object properties.

## Imported objects

| Object | Description |
| --- | --- |
| `<model>_rig` | The armature. Bones are named after the EDM nodes. |
| Meshes | One object per part, bound to the armature. |
| Empties | Connectors, attached to their bone. |
| Lights | Point lights, attached to their bone. |

The following custom properties are available to scripts:

| Property | Description |
| --- | --- |
| `edm_node_type` | EDM node type, such as `RenderNode` or `Connector` |
| `edm_name` | Original name of the node |
| `edm_parent_node` | Index of the parent node in the file |
| `edm_damage_arg` | Damage argument, or `-1` |
| `edm_is_collision` | Set on collision shells |
| `edm_lod_min`, `edm_lod_max` | Distance range of the level of detail, in metres |

For example, to select all parts that belong to a damage argument:

```python
import bpy

for obj in bpy.context.scene.objects:
    obj.select_set(obj.get("edm_damage_arg", -1) >= 0)
```

## Texture search

Textures are searched in the following places. File names are not
case-sensitive, and zip archives such as liveries are included.

1. The folder of the model and nearby `textures` folders
2. The **Extra Texture Folder**
3. Common DCS World installation folders on drives C, D and E

If DCS World is installed elsewhere, set **Extra Texture Folder** to the folder
that contains the textures.
