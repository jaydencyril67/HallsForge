"""Solid Boolean operations powered by the optional Manifold3D backend."""
from .errors import GeometryError
from .mesh import Mesh

_SUPPORTED={"union","difference","intersection"}


def boolean_mesh(a: Mesh, b: Mesh, operation="union"):
    """Run a robust solid Boolean. Returns None when the result is empty.

    Both inputs must be closed, consistently wound, positive-volume solids.
    Install HallsForge with the booleans extra to enable this operation.
    """
    if not isinstance(a,Mesh) or not isinstance(b,Mesh): raise TypeError("boolean_mesh expects two HallsForge Mesh values.")
    if operation not in _SUPPORTED: raise GeometryError(f"Unsupported Boolean operation: {operation!r}.")
    try:
        import manifold3d
        import trimesh
    except ImportError as exc:
        raise RuntimeError("Boolean operations require the optional dependency: pip install 'hallsforge[booleans]'.") from exc
    solids=[]
    for mesh in (a,b):
        solid=trimesh.Trimesh(vertices=mesh.vertices,faces=mesh.triangulated_faces(),process=False)
        if not solid.is_volume:
            raise GeometryError("Boolean inputs must be watertight, consistently wound, positive-volume solids.")
        solids.append(solid)
    try:
        result=trimesh.boolean.boolean_manifold(solids,operation=operation,check_volume=True)
    except Exception as exc:
        raise GeometryError(f"Manifold Boolean operation failed: {exc}") from exc
    if result is None or len(result.faces)==0 or len(result.vertices)<3:
        return None
    return Mesh(result.vertices,result.faces)
