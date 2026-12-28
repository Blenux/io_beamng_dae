# BeamNG DAE/CDAE Import/Export

A Blender extension for importing and exporting BeamNG.drive Collada (`.dae`) and Cached Collada (`.cdae`) mesh files. Uses a pure-Python native module for parsing and writing, with numpy-vectorized Blender mesh operations.

**Repository role:** public release source for GitHub Releases and the Blender extension site. The C++ `io_beamng_dae_dev` repository is local development/testing only.

## Features

- Import `.dae` (Collada XML) and `.cdae` (Cached Collada binary) files
- Export meshes to `.dae` or `.cdae` format
- Preserves vertices, normals, UVs (UV0/UV1), vertex colors, materials, sharp edges/faces, and node hierarchy transforms
- PBR material support (base color, roughness, metallic) via Principled BSDF
- Zstd-compressed CDAE binary format
- Drag-and-drop file import via Blender FileHandler
- Vectorized with numpy `foreach_get`/`foreach_set` for performance

## Requirements

- Blender 5.0.1 or later
- Python 3.11 or 3.13 (matching Blender's bundled Python)
- `zstandard` Python package (for CDAE zstd compression)

## Installation

1. Download or build the extension (see [Building](#building) below)
2. In Blender, go to **Edit > Preferences > Extensions**
3. Install from disk, selecting the `.zip` package or the extension folder

### Extension Repository (Recommended)

You can add this repository directly in Blender for automatic install and updates:

1. In Blender, go to **Edit > Preferences > Extensions**
2. Click **Repositories > [+] > Add Remote Repository**
3. Paste the repository URL:
   ```
   https://blenux.github.io/blender-extensions/index.json
   ```
4. The extension will appear in the list — click **Install** and **Update** as needed

### Manual Install

Download the `.zip` from [GitHub Releases](https://github.com/Blenux/io_beamng_dae/releases) and use **Install from Disk**.

## Usage

### Import

1. **File > Import > BeamNG Collada (.dae, .cdae)**
2. Select a `.dae` or `.cdae` file
3. Adjust scale and custom normals options if needed
4. Meshes are imported into a collection named after the file

### Export

1. **File > Export > BeamNG Collada (.dae, .cdae)**
2. Choose format: DAE (XML) or CDAE (binary)
3. Toggle selection-only, modifiers, custom normals, UV layers, scale
4. Export writes the file via the pure-Python native module

Drag-and-drop is also supported — drop `.dae`/`.cdae` files directly into Blender's viewport.

## Project Structure

```
io_beamng_dae_dev/
├── io_beamng_dae/                   # Blender extension (shipped as-is)
│   ├── __init__.py          # Addon registration
│   ├── blender_manifest.toml# Blender extension manifest
│   ├── operators/
│   │   ├── import_dae.py    # Import operator
│   │   └── export_dae.py    # Export operator
│   ├── core/
│   │   ├── mesh_builder.py  # Build Blender meshes from parsed data (import)
│   │   └── mesh_extractor.py# Extract Blender mesh data for export
│   ├── native/              # Pure-Python native module (replaces C++ cdae_native)
│   │   ├── __init__.py      # Module API (parse_dae, write_dae, parse_cdae, write_cdae)
│   │   ├── dae_parser.py    # DAE XML parser (xml.etree.ElementTree)
│   │   ├── dae_writer.py    # DAE XML writer
│   │   ├── cdae_parser.py   # CDAE binary parser (msgpack + zstd)
│   │   ├── cdae_writer.py   # CDAE binary writer
│   │   ├── msgpack_reader.py # Msgpack binary reader
│   │   └── msgpack_writer.py # Msgpack binary writer
│   ├── ui/
│   │   ├── import_panel.py  # Import options panel
│   │   ├── export_panel.py  # Export options panel
│   │   └── filehandler.py   # Drag-and-drop file handler
├── scripts/                 # Repo-level tooling
│   ├── package_zip.sh       # Package io_beamng_dae as zip
│   └── create_index.sh      # Generate index.json for Blender repository
├── tests/                   # Test suite
│   ├── conftest.py          # Pytest fixtures
│   └── test_roundtrip.py    # Import/export roundtrip tests
```

## Building

The extension uses a pure-Python native module (`io_beamng_dae/native/`) — no C++ compilation required.

### Prerequisites

- **`zstandard`** Python package (for CDAE zstd compression)

### Package the extension

```bash
./scripts/package_zip.sh
```

This produces a `.zip` file at the repo root that can be installed via Blender's **Install from Disk**.

## Releasing

**This pure-Python repository is the release source** for GitHub Releases and
the Blender extension site. The C++ `io_beamng_dae_dev` repository is local
development/testing only and must not be published to `blender-extensions`.

The release (`.zip` + `index.json`) is published to a separate
[blender-extensions](https://github.com/Blenux/blender-extensions) repository.

### Release workflow

```bash
# Build the zip, stage it in ../blender-extensions, regenerate index.json,
# then commit and push the extension site
./scripts/release.sh

# Stage only — no commit or push
DRY_RUN=1 ./scripts/release.sh
```

### Manual release workflow

```bash
# 1. Build the extension zip (outputs to repo root)
./scripts/package_zip.sh

# 2. Copy the zip to your blender-extensions repo
cp io_beamng_dae_v*.zip /path/to/blender-extensions/

# 3. Generate index.json using Blender's server-generate command
./scripts/create_index.sh /path/to/blender-extensions/

# 4. Commit and push the blender-extensions repo
```

The `index.json` is generated by Blender's `extension server-generate` command, which includes `archive_url`, `archive_size`, and `archive_hash` for each extension package.

## License

GPL-3.0-or-later
