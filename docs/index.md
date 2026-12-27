---
title: Home
layout: home
nav_order: 1
description: "Import DCS World EDM models into Blender with materials, textures, armature and animation."
permalink: /
---

# DCS EDM Importer for Blender
{: .fs-9 }

Import the `.edm` models used by DCS World into Blender, including materials,
textures, armature, skinning and argument-driven animation.
{: .fs-6 .fw-300 }

[Download](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/releases/latest){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View on GitHub](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer){: .btn .fs-5 .mb-4 .mb-md-0 }

---

## Features

| Area | What is imported |
| --- | --- |
| Geometry | Meshes with custom normals and every UV channel, split into one object per part |
| Materials | Principled BSDF materials with presets for glass, chrome, mirror and self-illuminated surfaces |
| Textures | Found next to the model, in DCS World installations and inside livery archives |
| Armature | One bone per animated node, posed with every argument at 0 |
| Skinning | Vertex groups and weights, bound to the armature |
| Animation | One action per DCS argument for position, rotation, scale and visibility |
| Levels of detail | The most detailed level is shown and the others are hidden |
| Attachments | Connectors, lights and optional collision shells |

EDM versions 8 and 10 are supported in Blender 4.0 and later, including 5.x.

## Getting started

1. [Install the add-on]({{ site.baseurl }}/installation/).
2. In Blender, choose **File → Import → DCS World EDM (.edm)**.
3. Select one or more files, and keep the default options for a first import.

{: .important }
Version 0.3.2 corrects misplaced parts and the orientation of the model.
Re-import models that were imported with an earlier version.

## Documentation

| Page | Contents |
| --- | --- |
| [Installation]({{ site.baseurl }}/installation/) | Release package, building from source, development setup |
| [Usage]({{ site.baseurl }}/usage/) | Import options, animation, hidden parts, custom properties |
| [Troubleshooting]({{ site.baseurl }}/troubleshooting/) | Common problems and how to report one |
| [Architecture]({{ site.baseurl }}/architecture/) | Code structure and import pipeline |
| [EDM format]({{ site.baseurl }}/format/) | Overview of the binary format |
| [Development]({{ site.baseurl }}/development/) | Tests, contributions and releases |

---

DCS World and the EDM format are the property of Eagle Dynamics SA. This is a
community project and is not affiliated with or endorsed by Eagle Dynamics.
