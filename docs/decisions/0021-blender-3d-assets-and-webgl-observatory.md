# ADR-0021: Blender 3D Assets and Three.js WebGL Observatory

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

`ADR-0020` introduced embodied organism morphology (`Anatomy`), 3D world coordinates (`Lands`, `Homes`, `Paths`, `Doors`, `Playground`), and non-blocking Observatory telemetry. While the pure-2D perspective projection prototype verified spatial concepts, a true real-time 3D WebGL scene with sculpted PBR assets delivers far richer spatial legibility, true lighting and reflections, and close-up inspection across desktop and mobile devices—without external CDN runtime dependencies.

## Decision

1. **Offline Vendored Three.js ESM + Binary glTF (`.glb`) Pipeline**:
   - Stage Three.js (`0.187.0`) ESM runtime and addons locally under `src/bigbang/web/vendor/three/`.
   - Sculpt and export compact PBR `.glb` assets (`land_island.glb`, `cozy_home.glb`, `rune_door.glb`, `playground_arena.glb`, `being_rig.glb`, `seed_crystal.glb`) via reproducible Blender `bpy` script `scripts/build_blender_assets.py` into `src/bigbang/web/assets/`.
2. **Stdlib Observatory Static MIME & Packaging Support (`src/bigbang/observatory.py`, `pyproject.toml`)**:
   - `_serve_static()` serves `.glb` as `model/gltf-binary`, `.gltf` as `model/gltf+json; charset=utf-8`, and `.js`/`.mjs` as `application/javascript; charset=utf-8`.
   - `pyproject.toml` `[tool.setuptools.package-data]` includes `web/*`, `web/assets/*.glb`, and `web/vendor/**/*` so packaged wheels retain all 3D runtime assets.

## Consequences

- The Observatory serves a full offline PBR Three.js WebGL biosphere with zero external network dependencies.
- All backend APIs (`/api/universe`, `/api/beings/<id>/world`, `/api/pulse`) and deterministic Kernel/eval suites remain unchanged and decoupled from client rendering.
