---
title: Installation
layout: default
nav_order: 2
permalink: /installation/
---

# Installation
{: .no_toc }

The release package is the right choice for most users. Building from source
and linking the source folder are intended for development.
{: .fs-5 .fw-300 }

1. TOC
{:toc}

---

## Requirements

Blender 4.0 or later, including 5.x. The add-on has no other dependencies.

## Release package

1. Download `dcs_edm_importer-<version>.zip` from the
   [latest release](https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer/releases/latest).
   Do not extract it.
2. In Blender, open **Edit → Preferences → Add-ons**.
3. Choose **Install from Disk** from the menu in the top right corner. In
   Blender 4.0 and 4.1, click **Install** instead.
4. Select the zip file and enable **DCS World EDM Importer**.

To update, install the new package the same way and restart Blender.

## Building from source

Build from source to use changes that have not been released yet.

```powershell
git clone https://github.com/devozdemirhasancan/DCS-EDM-Blender-Importer.git
cd DCS-EDM-Blender-Importer
.\build.ps1
```

The script writes `build/dcs_edm_importer-<version>.zip`. Install it as
described above.

## Linking the source folder

For development, link the `dcs_edm_importer` folder into Blender's add-on
directory so that changes do not require a new package.

| System | Add-on directory |
| --- | --- |
| Windows | `%APPDATA%\Blender Foundation\Blender\<version>\scripts\addons\` |
| macOS | `~/Library/Application Support/Blender/<version>/scripts/addons/` |
| Linux | `~/.config/blender/<version>/scripts/addons/` |

```powershell
# Windows, in an elevated PowerShell. Adjust the Blender version.
New-Item -ItemType SymbolicLink `
  -Path "$env:APPDATA\Blender Foundation\Blender\4.5\scripts\addons\dcs_edm_importer" `
  -Target "$pwd\dcs_edm_importer"
```

```bash
# Linux. Adjust the Blender version.
ln -s "$(pwd)/dcs_edm_importer" ~/.config/blender/4.5/scripts/addons/dcs_edm_importer
```

Restart Blender and enable the add-on. Afterwards, **Reload Scripts** picks up
changes to existing modules.

## Verifying the installation

**File → Import** should contain **DCS World EDM (.edm)**. If it does not:

- Check that **DCS World EDM Importer** is enabled in the add-on preferences.
- Look for errors in the system console (**Window → Toggle System Console** on
  Windows).
- See [Troubleshooting]({{ site.baseurl }}/troubleshooting/).
