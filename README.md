# DCS EDM Importer for Blender

[![CI](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/actions/workflows/ci.yml/badge.svg)](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/devozdemirhasancan/DCS-EDM-Blender-Importer)](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/releases/latest)
[![Blender](https://img.shields.io/badge/Blender-4.0%2B-orange.svg)](https://www.blender.org/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A Blender add-on that imports the `.edm` models used by DCS World, including
materials, textures, armature, skinning and argument-driven animation.

[Documentation](https://devozdemirhasancan.github.io/DCS-EDM-Blender-Importer/) ·
[Download](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/releases/latest) ·
[Wiki](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/wiki) ·
[Report a problem](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/issues)

## Features

| Area | What is imported |
| --- | --- |
| Geometry | Meshes with custom normals and every UV channel. Geometry shared by several parts is split into one object per part. |
| Materials | Principled BSDF materials, with presets for glass, chrome, mirror and self-illuminated surfaces. |
| Textures | Found automatically next to the model, in DCS World installations and inside livery archives. |
| Armature | One bone per animated node, in the pose DCS shows with every argument at 0. |
| Skinning | Vertex groups and weights, bound to the armature. |
| Animation | One action per DCS argument, covering position, rotation, scale and visibility. |
| Levels of detail | The most detailed level is shown and the others are hidden. |
| Attachments | Connectors as empties, light nodes as point lights, optional collision shells. |

EDM versions 8 and 10 are supported.

## Requirements

Blender 4.0 or later, including 5.x. There are no other dependencies.

## Installation

1. Download `dcs_edm_importer-<version>.zip` from the
   [latest release](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/releases/latest).
2. In Blender, open **Edit → Preferences → Add-ons** and choose
   **Install from Disk** (**Install** in Blender 4.0 and 4.1).
3. Select the zip file and enable **DCS World EDM Importer**.

To build the zip yourself, run `build.ps1`. The
[installation guide](https://devozdemirhasancan.github.io/DCS-EDM-Blender-Importer/installation/)
covers building from source and development setups.

## Usage

Choose **File → Import → DCS World EDM (.edm)** and select one or more files.

An argument value of 0 is at frame 1 and a value of 1 is at frame 101. To
preview another argument, select the armature and pick the action named
`<model>_arg<number>` in the Action Editor. The
[usage guide](https://devozdemirhasancan.github.io/DCS-EDM-Blender-Importer/usage/)
describes every import option, hidden parts and the `edm_*` custom properties
available to scripts.

## Changes in 0.3.2

**Fixed**

- Misplaced and rotated parts: shared geometry is now assigned to the correct
  part, and animated parts are placed using their keyframes.
- Animations follow the complete EDM transform chain.
- Skinned meshes use the correct bones and bind matrices.
- `NumberNode` meshes are read instead of skipped, and an item with an unknown
  layout no longer affects the items around it.
- Animations can be imported in Blender 5.x.

**Changed**

- Models are now imported upright. They are rotated by 180° around the X axis
  compared with earlier versions, which matters when combining old and new
  imports.
- Lower levels of detail, and parts that DCS hides when every argument is 0,
  are hidden after import. Visibility arguments now also apply in the viewport.

## Compatibility

Version 0.3.2 was tested in Blender 4.5 LTS and 5.3 by importing models
created with Eagle Dynamics' own Blender exporter and comparing them with the
original scenes. Reports on models shipped with DCS World are welcome; see the
[compatibility matrix](wiki/Compatibility-Matrix.md).

## Limitations

- Each argument is a separate action. If several arguments move the same bone,
  combining them in Blender may differ slightly from DCS World.
- The digits of a `NumberNode` are imported, but the argument that changes them
  is not animated.
- Exporting to EDM is not supported. Eagle Dynamics provides an official
  exporter for that purpose.

## Development

The parser in `dcs_edm_importer/edm` is plain Python and does not depend on
Blender.

```bash
python tests/test_synthetic.py
blender -b --factory-startup --python-exit-code 1 --python tests/test_synthetic.py
```

The first command tests the parser. The second also imports a generated model
and checks its geometry and animation. See the
[development guide](https://devozdemirhasancan.github.io/DCS-EDM-Blender-Importer/development/)
and [contributing guide](wiki/Contributing.md) before opening a pull request.

## Türkçe

DCS World'ün `.edm` modellerini Blender 4.0 ve üzerine aktaran bir eklentidir.
Geometri, malzeme, doku, iskelet, skin ağırlıkları ve argüman animasyonları
desteklenir. Kurulum için son sürümün zip dosyasını indirip Blender'da
**Preferences → Add-ons → Install from Disk** ile seçin, ardından
**File → Import → DCS World EDM (.edm)** menüsünü kullanın.

## Credits

The EDM format was first documented by
[ndevenish/Blender_ioEDM](https://github.com/ndevenish/Blender_ioEDM) in the
[EDM Specification](https://ndevenish.github.io/Blender_ioEDM/EDM_Specification.html).

Released under the [MIT License](LICENSE). DCS World and the EDM format are the
property of Eagle Dynamics SA. This is a community project and is not
affiliated with or endorsed by Eagle Dynamics.
