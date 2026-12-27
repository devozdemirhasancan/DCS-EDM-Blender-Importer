---
title: Architecture
layout: default
nav_order: 4
permalink: /architecture/
---

# Architecture
{: .no_toc }

The add-on consists of a parser that does not depend on Blender, and a set of
modules that build the Blender scene from the parsed data.
{: .fs-5 .fw-300 }

1. TOC
{:toc}

---

## Module map

```
dcs_edm_importer/
├── __init__.py            # bl_info + register/unregister, reload-aware
├── blender_manifest.toml  # Blender 4.2+ Extension manifest
│
├── edm/                   # pure-Python parser (no bpy dependency)
│   ├── reader.py          # low-level binary primitives
│   ├── types.py           # dataclasses for every node / material
│   └── parser.py          # named-type dispatch + recovery
│
├── blender/               # Blender scene construction
│   ├── transforms.py      # axis correction + world-matrix walker
│   ├── textures.py        # cached, multi-path texture resolver
│   ├── materials.py       # MATERIAL_NAME-aware Principled BSDF
│   ├── meshes.py          # mesh + UV flip + multi-parent split + skin weights
│   ├── armature.py        # rig + per-argument actions
│   ├── visibility.py      # hidden LODs, visibility actions
│   ├── extras.py          # connectors, light nodes
│   └── importer.py        # top-level orchestration
│
└── ui/
    └── operator.py        # ImportHelper File→Import operator
```

## Phase pipeline

`importer.import_edm` runs the following phases.

```
.edm file
   │
   │  edm.parse_edm
   ▼
ParsedEDM ──┐ (plain data)
            │
            ▼
  ┌─────────────────────────┐
  │  blender.importer       │
  │  ───────────────────────│
  │  1. make collection     │
  │  2. axis matrix         │
  │  3. texture resolver    │
  │  4. armature builder    │  → bone_for_node map
  │  5. mesh builder        │  ← consumes bone_for_node for skin weights
  │  6. extras (lights/...) │
  │  7. parent-to-bone      │
  │  8. LODs & visibility   │
  └─────────────────────────┘
            │
            ▼
   Blender scene
```

## Parser package

`dcs_edm_importer/edm` uses only the Python standard library. It can be tested
without Blender and used in other tools.

The parser exposes a small public API:

```python
from dcs_edm_importer.edm import parse_edm

data = parse_edm("path/to/aircraft.edm")
print(f"version={data.version}, render_nodes={len(data.render_nodes)}")
for material in data.materials:
    print(material.name, material.material_name, material.textures)
```

## How node parsing works

`EDMFileParser` maps every EDM type name to a reader method. To add a node
type:

1. Write a reader method that returns a dataclass from `edm.types`.
2. Register it under the EDM type name in `_build_dispatch`.

Each reader method consumes exactly the bytes its node owns and returns
a fully populated dataclass. The base helper `_read_base_node` covers
the universal `name + version + properties_set` header.

## How recovery works

When a render item can't be read, or is followed by data the parser doesn't
know, `EDMFileParser._resync`:

1. Scans forward for the string-table index of a known render-item type or
   category name.
2. Accepts a match only if the whole item parses from there, its indices are
   in range, and it ends where another item can start. Those index values are
   small numbers that also turn up by chance inside vertex data.
3. Logs how many bytes were skipped and continues from there.
4. If nothing matches, keeps the items decoded so far and stops.

## Coordinate systems

EDM files are **Y-up** (DCS / OpenSceneGraph convention). Blender is
**Z-up**. The conversion is a single +90° rotation around X, computed
once per import in
`blender.transforms.axis_correction_matrix` and applied to the objects rather
than to each vertex.

Matrices in EDM files are **column-major** (OpenGL); Blender's
`mathutils.Matrix` is **row-major**, so we transpose every read matrix
once in `edm_matrix_to_blender`.

Quaternions in EDM are stored `(x, y, z, w)`; Blender's `Quaternion`
takes `(w, x, y, z)`. The parser does this swap once on read so all
downstream code can use Blender's convention.

## Testing

| File                              | What it tests                                                        |
| --------------------------------- | -------------------------------------------------------------------- |
| `tests/test_synthetic.py`         | Parser and (inside Blender) scene checks on a file built in memory.  |
| `tests/test_parser.py`            | Smoke-test: every .edm in repo root parses without exceptions.       |
| `tests/test_data_integrity.py`    | Spot-checks dataclass fields populate correctly.                     |
| `tests/diagnostic.py`             | Diagnostic dump of node-type counts.                                 |
| `tests/diagnostic_render.py`      | Per-item byte-size dump for the RENDER_NODES category.               |
| `tests/probe_lookup.py`           | Prints the v10 string lookup table.                                  |
| `tests/probe_numbernode.py`       | Historical tool from the analysis of `NumberNode`.                   |

CI runs the synthetic and smoke tests on Python 3.10 and 3.11 against every push and
PR — see [`.github/workflows/ci.yml`](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/blob/main/.github/workflows/ci.yml).
