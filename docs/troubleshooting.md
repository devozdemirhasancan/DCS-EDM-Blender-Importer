---
title: Troubleshooting
layout: default
nav_order: 6
permalink: /troubleshooting/
---

# Troubleshooting
{: .no_toc }

The importer writes its messages to the system console, prefixed with `[EDM]`.
On Windows, open it with **Window → Toggle System Console**. On macOS and
Linux, start Blender from a terminal.
{: .fs-5 .fw-300 }

1. TOC
{:toc}

---

## Parts are misplaced or rotated

Versions before 0.3.2 placed some parts incorrectly. Update the add-on and
import the model again. If parts are still misplaced,
[report the problem](#reporting-a-problem).

## The model is upside down

Versions before 0.3.2 rotated models in the wrong direction. Update the add-on
and import the model again.

With a current version, check that **DCS Y-up Correction** is enabled in the
import options.

## Parts are missing

Some parts are hidden on purpose: lower levels of detail, and parts that DCS
World does not show when every argument is 0. See
[Hidden parts]({{ site.baseurl }}/usage/#hidden-parts).

If only connectors or a few meshes appear, look for messages like these in the
console:

```
[EDM] Warning: RENDER_NODES item 11/319 (model::SomeNode) at byte 1665269: ...
[EDM] Recovered: skipped 3642 bytes of unknown data
```

They mean that the file contains data the importer does not know. The importer
continues with the next item it can read. If the console says `stopped after N
item(s)`, the rest of that category could not be read. In both cases, please
report the problem.

## Nothing is imported

The console shows the reason:

- `Not an EDM file`: the selected file is not an EDM model.
- `Unsupported EDM version`: only versions 8 and 10 are supported.

## Textures are missing

The console lists every texture that was not found:

```
[EDM] Texture not found on disk: 'f16_bl50_main_1'
```

Set **Extra Texture Folder** to the folder or livery that contains the file.
See [Texture search]({{ site.baseurl }}/usage/#texture-search) for the places
that are searched.

## Materials look flat or grey

If the textures were found, the material type probably has no preset yet. The
imported texture is still available in the Shader Editor. Please report the
name of the material.

## Animations look wrong

Versions before 0.3.2 applied animations incompletely. Update the add-on and
import the model again.

If several arguments move the same bone, combining their actions may differ
from DCS World. Check them one at a time.

## The import is slow

Large models can take a while, and most of the time is often spent searching
for textures. Turning off **Import Animations** and **Import Lights** reduces
the work.

## Reporting a problem

Open an [issue](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/issues)
and include:

- The add-on version and the Blender version
- The name of the aircraft or mod and the path of the `.edm` file
- The complete console output of the import
- A screenshot of the result

Attach the model only if you have the right to share it.
