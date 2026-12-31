"""Safe, versioned JSON persistence for procedural geometry projects."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from .errors import GeometryError
from .graph import NodeGraph
from .mesh import Mesh
from .modifier_stack import ModifierStack


PROJECT_FORMAT = "hallsforge_project"
PROJECT_VERSION = 1


def _encode(value):
    if isinstance(value, Mesh):
        return {
            "__hf_type__": "mesh",
            "vertices": _encode(value.vertices),
            "faces": _encode(value.faces),
            "uvs": _encode(value.uvs),
            "corner_uvs": _encode(value.corner_uvs),
            "vertex_attributes": _encode(value.vertex_attributes),
            "face_attributes": _encode(value.face_attributes),
            "corner_attributes": _encode(value.corner_attributes),
        }
    if isinstance(value, np.ndarray):
        return {
            "__hf_type__": "ndarray",
            "dtype": value.dtype.str,
            "shape": list(value.shape),
            "data": value.tolist(),
        }
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Mapping):
        return {str(key): _encode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(item) for item in value]
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not np.isfinite(value):
            raise GeometryError("Project values must not contain NaN or infinity.")
        return value
    raise GeometryError(f"Cannot save project value of type {type(value).__name__}.")


def _decode(value):
    if isinstance(value, list):
        return [_decode(item) for item in value]
    if not isinstance(value, dict):
        return value
    kind = value.get("__hf_type__")
    if kind == "ndarray":
        array = np.asarray(value.get("data"), dtype=np.dtype(value.get("dtype")))
        if list(array.shape) != value.get("shape"):
            raise GeometryError("Stored array shape does not match its data.")
        if array.dtype.kind in "fc" and not np.isfinite(array).all():
            raise GeometryError("Stored arrays must contain finite values.")
        return array
    if kind == "mesh":
        return Mesh(
            _decode(value["vertices"]), _decode(value["faces"]),
            _decode(value.get("uvs")), _decode(value.get("corner_uvs")),
            _decode(value.get("vertex_attributes", {})),
            _decode(value.get("face_attributes", {})),
            _decode(value.get("corner_attributes", {})),
        )
    if kind is not None:
        raise GeometryError(f"Unknown HallsForge project value type {kind!r}.")
    return {key: _decode(item) for key, item in value.items()}


class GeometryProject:
    """Native editable project containing a procedural graph and modifier stacks."""
    def __init__(self, graph=None, *, output_node=None, modifier_stacks=None,
                 metadata=None):
        self.graph = graph or NodeGraph()
        if not isinstance(self.graph, NodeGraph):
            raise TypeError("GeometryProject graph must be a NodeGraph.")
        self.output_node = output_node
        self.modifier_stacks = dict(modifier_stacks or {})
        if any(not isinstance(name, str) or not isinstance(stack, ModifierStack)
               for name, stack in self.modifier_stacks.items()):
            raise TypeError("Project modifier_stacks must map names to ModifierStack objects.")
        self.metadata = dict(metadata or {})
        _encode(self.metadata)

    def evaluate(self, output_node=None, *, use_cache=True):
        target = output_node or self.output_node
        if target is None:
            raise GeometryError("Project has no output node.")
        result = self.graph.evaluate(target, use_cache=use_cache)
        if not isinstance(result, Mesh):
            raise GeometryError("Project output node did not evaluate to a Mesh.")
        return result

    def to_dict(self):
        return {
            "format": PROJECT_FORMAT,
            "version": PROJECT_VERSION,
            "metadata": _encode(self.metadata),
            "graph": _encode(self.graph.to_dict()),
            "output_node": self.output_node,
            "modifier_stacks": {
                name: _encode(stack.to_dict())
                for name, stack in sorted(self.modifier_stacks.items())
            },
        }

    @classmethod
    def from_dict(cls, payload):
        if not isinstance(payload, Mapping) or payload.get("format") != PROJECT_FORMAT:
            raise GeometryError("File is not a HallsForge project.")
        if payload.get("version") != PROJECT_VERSION:
            raise GeometryError(
                f"Unsupported HallsForge project version {payload.get('version')!r}; "
                f"expected {PROJECT_VERSION}."
            )
        graph_data = _decode(payload.get("graph"))
        graph = NodeGraph.from_dict(graph_data)
        stacks = {
            name: ModifierStack.from_dict(_decode(data))
            for name, data in payload.get("modifier_stacks", {}).items()
        }
        project = cls(
            graph, output_node=payload.get("output_node"),
            modifier_stacks=stacks, metadata=_decode(payload.get("metadata", {})),
        )
        graph.validate(require_complete=False)
        return project


def save_project(project, path):
    if not isinstance(project, GeometryProject):
        raise TypeError("save_project expects a GeometryProject.")
    target = Path(path)
    if target.suffix.lower() != ".hfp":
        target = target.with_suffix(".hfp")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        target.write_text(json.dumps(project.to_dict(), indent=2, sort_keys=True,
                                     allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, TypeError, ValueError) as exc:
        raise GeometryError(f"Could not save HallsForge project: {exc}") from exc
    return target


def load_project(path):
    source = Path(path)
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GeometryError(f"Could not load HallsForge project: {exc}") from exc
    return GeometryProject.from_dict(payload)


__all__ = [
    "GeometryProject", "PROJECT_FORMAT", "PROJECT_VERSION",
    "load_project", "save_project",
]
