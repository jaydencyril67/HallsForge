"""Repeatable geometry timing and memory benchmark for HallsForge CI."""
from __future__ import annotations
import argparse, json, resource, tempfile, time, tracemalloc
from pathlib import Path
import numpy as np
from hallsforge import Mesh, bevel_edges, export_glb, mesh_quality_report, remesh_voxel, subdivide_catmull_clark

ENGINE_VERSION = "0.10.0"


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
        _, row["operations"]["subdivision"] = measure(lambda current=mesh: subdivide_catmull_clark(current, iterations=1))
        edges = mesh.edges
        lengths = np.linalg.norm(mesh.vertices[edges[:, 0]] - mesh.vertices[edges[:, 1]], axis=1)
        _, row["operations"]["bevel"] = measure(lambda current=mesh, edge=tuple(map(int, edges[0])), width=float(lengths.min()) * 0.04:
            bevel_edges(current, width, edges=[edge], segments=2))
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
    parser.add_argument("--output", default="artifacts/hallsforge-0.10.0-benchmarks.json")
    args = parser.parse_args()
    result = run_benchmarks(Path(args.output))
    print(json.dumps({"engine_version": result["engine_version"], "levels": len(result["levels"]), "output": args.output}, indent=2))


if __name__ == "__main__":
    main()
