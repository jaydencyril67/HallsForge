"""Repeatable geometry timing and memory benchmark for HallsForge CI."""
from __future__ import annotations
import argparse, json, resource, tempfile, time, tracemalloc
from pathlib import Path
import numpy as np
from hallsforge import (Mesh, bevel_edges, compute_corner_normals, compute_tangents, export_glb, mesh_quality_report, remesh_voxel, subdivide_catmull_clark, face_adjacency, transfer_mesh_attributes, project_to_surface, unwrap_uv, __version__)

ENGINE_VERSION = __version__


def measure(operation):
    tracemalloc.start()
    started = time.perf_counter()
    result = operation()
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return result, {"seconds": round(elapsed, 6), "python_peak_allocated_bytes": int(peak),
                    "process_peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)}


def run_benchmarks(output: Path):
    base, rows = Mesh.cube(), []
    for level in range(4):
        mesh = base
        for _ in range(level):
            mesh = subdivide_catmull_clark(mesh, iterations=1)
        row = {"subdivision_level": level, "input_vertices": mesh.vertex_count,
               "input_faces": mesh.face_count, "operations": {}}
        uv_mesh, row["operations"]["uv_unwrap"] = measure(
            lambda current=mesh: unwrap_uv(current)
        )
        _, row["operations"]["corner_normals"] = measure(
            lambda current=uv_mesh: compute_corner_normals(current)
        )
        _, row["operations"]["uv_tangent_frames"] = measure(
            lambda current=uv_mesh: compute_tangents(current)
        )
        row["uv_corner_count"] = uv_mesh.corner_count
        transfer_source = Mesh(
            uv_mesh.vertices, uv_mesh.faces,
            corner_uvs=uv_mesh.corner_uvs,
            vertex_attributes={"weight": np.linalg.norm(uv_mesh.vertices, axis=1)},
            face_attributes={"region": np.arange(uv_mesh.face_count, dtype=np.int32)},
            corner_attributes={"loop_id": np.arange(uv_mesh.corner_count, dtype=np.int32)},
        )
        transfer_target = subdivide_catmull_clark(mesh, iterations=1)
        _, row["operations"]["attribute_transfer"] = measure(
            lambda source=transfer_source, target=transfer_target: transfer_mesh_attributes(source, target)
        )
        row["attribute_transfer_target_vertices"] = transfer_target.vertex_count
        projection_query = Mesh(mesh.vertices + np.array([0.0, 0.0, 0.02]), mesh.faces)
        _, row["operations"]["retopology_projection"] = measure(
            lambda query=projection_query, reference=mesh: project_to_surface(query, reference)
        )
        _, row["operations"]["subdivision"] = measure(lambda current=mesh: subdivide_catmull_clark(current, iterations=1))
        adjacency = face_adjacency(mesh)
        face_normals = []
        for face in mesh.faces:
            points = mesh.vertices[np.asarray(face, dtype=int)]
            normal = np.sum(np.cross(points, np.roll(points, -1, axis=0)), axis=0)
            length = float(np.linalg.norm(normal))
            face_normals.append(normal / length if length > 1e-12 else np.zeros(3))
        candidates = []
        for edge, incident in adjacency.items():
            if len(incident) != 2:
                continue
            cosine = float(np.clip(np.dot(face_normals[incident[0]], face_normals[incident[1]]), -1.0, 1.0))
            if cosine < 0.99999 and cosine > -0.999:
                candidates.append((cosine, edge))
        candidates.sort(key=lambda item: item[0])
        lengths = np.linalg.norm(mesh.vertices[mesh.edges[:, 0]] - mesh.vertices[mesh.edges[:, 1]], axis=1)
        bevel_width = float(lengths.min()) * 0.04
        def bevel_sample(current=mesh, choices=candidates, width=bevel_width):
            last_error = None
            for _, edge in choices[:24]:
                try:
                    return bevel_edges(current, width, edges=[edge], segments=2, method="auto")
                except Exception as exc:
                    last_error = exc
            raise RuntimeError("No stable two-face crease was available for the bevel benchmark.") from last_error
        _, row["operations"]["bevel"] = measure(bevel_sample)
        extent = float(np.max(mesh.bounds[1] - mesh.bounds[0]))
        remeshed, row["operations"]["voxel_remesh"] = measure(lambda current=mesh, pitch=extent / 18.0:
            remesh_voxel(current, pitch, max_voxels=500_000))
        row["voxel_remesh_vertices"] = remeshed.vertex_count
        with tempfile.TemporaryDirectory(prefix="hallsforge-bench-") as directory:
            target = Path(directory) / "benchmark.glb"
            _, row["operations"]["glb_export"] = measure(lambda current=mesh, path=target:
                export_glb(current, path, name="HallsForge benchmark"))
            row["glb_bytes"] = target.stat().st_size
        row["quality"] = mesh_quality_report(mesh)
        rows.append(row)
    payload = {"engine_version": ENGINE_VERSION, "benchmark": "geometry-performance", "levels": rows,
               "notes": {"timings": "Wall-clock measurements from the current CI runner; compare trends, not absolute guarantees.",
                         "memory": "Python traced peak allocations are per operation; process peak RSS is cumulative high-water memory."}}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=f"artifacts/hallsforge-{ENGINE_VERSION}-benchmarks.json")
    args = parser.parse_args()
    result = run_benchmarks(Path(args.output))
    print(json.dumps({"engine_version": result["engine_version"], "levels": len(result["levels"]), "output": args.output}, indent=2))


if __name__ == "__main__":
    main()
