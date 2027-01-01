"""Deterministic procedural geometry graphs and memoized evaluation."""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Callable, Mapping

import numpy as np

from .errors import GeometryError
from .mesh import Mesh


@dataclass(frozen=True, slots=True)
class SocketRef:
    """Reference to the primary output of another graph node."""
    node_id: str
    socket: str = "geometry"


@dataclass(slots=True)
class GeometryNode:
    """One operation in a procedural graph."""
    node_id: str
    operation: str
    parameters: dict[str, Any] = field(default_factory=dict)
    inputs: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class OperationSpec:
    """Registered, typed evaluator for a graph operation."""
    name: str
    evaluator: Callable[[dict[str, Any], dict[str, Any]], Any]
    required_inputs: tuple[str, ...] = ()
    input_types: Mapping[str, str] = field(default_factory=dict)
    output_type: str = "geometry"


class OperationRegistry:
    """Explicit registry; project files never import or execute arbitrary code."""
    def __init__(self):
        self._operations: dict[str, OperationSpec] = {}

    def register(self, name, evaluator, *, required_inputs=(), input_types=None,
                 output_type="geometry", replace=False):
        if not isinstance(name, str) or not name.strip() or "." not in name:
            raise GeometryError("Operation names must be non-empty namespaced strings.")
        if not callable(evaluator):
            raise TypeError("Operation evaluator must be callable.")
        if name in self._operations and not replace:
            raise GeometryError(f"Operation {name!r} is already registered.")
        required = tuple(required_inputs)
        types = dict(input_types or {})
        if any(not isinstance(key, str) or not key for key in required):
            raise GeometryError("Required input socket names must be non-empty strings.")
        if any(kind not in ("mesh", "geometry", "any") for kind in types.values()):
            raise GeometryError("Socket types must be 'mesh', 'geometry', or 'any'.")
        if not set(required).issubset(types):
            raise GeometryError("Every required input must have a declared socket type.")
        spec = OperationSpec(name, evaluator, required, types, output_type)
        self._operations[name] = spec
        return spec

    def get(self, name):
        try:
            return self._operations[name]
        except KeyError as exc:
            raise GeometryError(f"Unknown graph operation {name!r}.") from exc

    def names(self):
        return tuple(sorted(self._operations))


OPERATIONS = OperationRegistry()


def register_operation(name, evaluator, **options):
    """Register a custom operation for this Python process."""
    return OPERATIONS.register(name, evaluator, **options)


def _digest_value(value):
    digest = hashlib.blake2b(digest_size=20)

    def feed(item):
        if isinstance(item, Mesh):
            digest.update(b"Mesh")
            feed(item.vertices)
            feed(item.faces)
            feed(item.uvs)
            feed(item.corner_uvs)
            feed(item.vertex_attributes)
            feed(item.face_attributes)
            feed(item.corner_attributes)
        elif isinstance(item, np.ndarray):
            array = np.ascontiguousarray(item)
            digest.update(b"ndarray")
            digest.update(array.dtype.str.encode("utf-8"))
            digest.update(repr(array.shape).encode("ascii"))
            digest.update(array.tobytes())
        elif isinstance(item, np.generic):
            feed(item.item())
        elif callable(item):
            digest.update(b"callable")
            feed(getattr(item, "__module__", ""))
            feed(getattr(item, "__qualname__", type(item).__qualname__))
            closure = getattr(item, "__closure__", None) or ()
            for cell in closure:
                try:
                    feed(cell.cell_contents)
                except (TypeError, ValueError):
                    digest.update(type(cell).__qualname__.encode("utf-8"))
        elif hasattr(item, "__dataclass_fields__"):
            digest.update((type(item).__module__ + "." + type(item).__qualname__).encode("utf-8"))
            for field_name in item.__dataclass_fields__:
                feed(field_name)
                feed(getattr(item, field_name))
        elif hasattr(item, "__dict__"):
            digest.update((type(item).__module__ + "." + type(item).__qualname__).encode("utf-8"))
            feed(vars(item))
        elif isinstance(item, Mapping):
            digest.update(b"mapping")
            for key in sorted(item, key=lambda part: str(part)):
                feed(str(key))
                feed(item[key])
        elif isinstance(item, (list, tuple)):
            digest.update(b"sequence")
            digest.update(str(len(item)).encode("ascii"))
            for part in item:
                feed(part)
        elif item is None:
            digest.update(b"none")
        elif isinstance(item, (str, int, float, bool)):
            digest.update(type(item).__name__.encode("ascii"))
            digest.update(repr(item).encode("utf-8"))
        else:
            raise GeometryError(
                f"Value of type {type(item).__name__} cannot be fingerprinted; "
                "use arrays, meshes, mappings, sequences, or scalar values."
            )

    feed(value)
    return digest.hexdigest()


class EvaluationCache:
    """Bounded least-recently-used content cache with defensive ownership."""

    def __init__(self, max_entries=256):
        if int(max_entries) != max_entries or max_entries < 1:
            raise GeometryError("max_entries must be a positive integer.")
        self.max_entries = int(max_entries)
        self._values: OrderedDict[str, Any] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key):
        if key not in self._values:
            self.misses += 1
            return None
        self.hits += 1
        self._values.move_to_end(key)
        return deepcopy(self._values[key])

    def put(self, key, value):
        if key in self._values:
            self._values.move_to_end(key)
        elif len(self._values) >= self.max_entries:
            self._values.popitem(last=False)
        self._values[key] = deepcopy(value)

    def clear(self):
        self._values.clear()
        self.hits = 0
        self.misses = 0

    @property
    def size(self):
        return len(self._values)


class NodeGraph:
    """A typed, acyclic data-flow graph for procedural geometry.

    Literal operation arguments live in node.parameters. Socket values and
    links live in node.inputs. Every operation has one primary geometry output.
    """
    def __init__(self, name="HallsForge Graph", *, registry=None, cache=None):
        if not isinstance(name, str) or not name.strip():
            raise GeometryError("Graph name must be a non-empty string.")
        self.name = name
        self.registry = registry or OPERATIONS
        self.cache = cache or EvaluationCache()
        self.nodes: dict[str, GeometryNode] = {}
        self._next_id = 1

    def add_node(self, operation, *, node_id=None, **parameters):
        spec = self.registry.get(operation)
        if node_id is None:
            while f"node_{self._next_id:03d}" in self.nodes:
                self._next_id += 1
            node_id = f"node_{self._next_id:03d}"
            self._next_id += 1
        if not isinstance(node_id, str) or not node_id.strip():
            raise GeometryError("Node IDs must be non-empty strings.")
        if node_id in self.nodes:
            raise GeometryError(f"Node ID {node_id!r} already exists.")
        self.nodes[node_id] = GeometryNode(node_id, spec.name, deepcopy(parameters), {})
        return node_id

    def connect(self, source_node, target_node, input_name, *, source_socket="geometry"):
        if source_node not in self.nodes or target_node not in self.nodes:
            raise GeometryError("Both source and target nodes must exist before connecting.")
        target_spec = self.registry.get(self.nodes[target_node].operation)
        if input_name not in target_spec.input_types:
            raise GeometryError(f"Operation {target_spec.name!r} has no input socket {input_name!r}.")
        if source_socket != "geometry":
            raise GeometryError("Only the primary 'geometry' output socket is available.")
        source_type = self.registry.get(self.nodes[source_node].operation).output_type
        expected = target_spec.input_types[input_name]
        if expected == "mesh" and source_type != "mesh":
            raise GeometryError(f"Socket {input_name!r} requires mesh output, got {source_type!r}.")
        if target_node == source_node or self._depends_on(source_node, target_node):
            raise GeometryError("Connecting these nodes would create a dependency cycle.")
        self.nodes[target_node].inputs[input_name] = SocketRef(source_node, source_socket)
        return self

    def set_input(self, node_id, input_name, value):
        if node_id not in self.nodes:
            raise GeometryError(f"Unknown node {node_id!r}.")
        spec = self.registry.get(self.nodes[node_id].operation)
        if input_name not in spec.input_types:
            raise GeometryError(f"Operation {spec.name!r} has no input socket {input_name!r}.")
        self.nodes[node_id].inputs[input_name] = deepcopy(value)
        return self

    def set_parameter(self, node_id, name, value):
        if node_id not in self.nodes:
            raise GeometryError(f"Unknown node {node_id!r}.")
        if not isinstance(name, str) or not name:
            raise GeometryError("Parameter names must be non-empty strings.")
        self.nodes[node_id].parameters[name] = deepcopy(value)
        return self

    def remove_node(self, node_id):
        if node_id not in self.nodes:
            raise GeometryError(f"Unknown node {node_id!r}.")
        dependents = [
            node.node_id for node in self.nodes.values()
            if any(isinstance(value, SocketRef) and value.node_id == node_id
                   for value in node.inputs.values())
        ]
        if dependents:
            raise GeometryError(f"Cannot remove node; it is still used by {dependents}.")
        del self.nodes[node_id]
        return self

    def _depends_on(self, start, target):
        pending = [start]
        visited = set()
        while pending:
            current = pending.pop()
            if current == target:
                return True
            if current in visited or current not in self.nodes:
                continue
            visited.add(current)
            pending.extend(value.node_id for value in self.nodes[current].inputs.values()
                           if isinstance(value, SocketRef))
        return False

    def validate(self, *, output_node=None, require_complete=True):
        if output_node is not None and output_node not in self.nodes:
            raise GeometryError(f"Unknown output node {output_node!r}.")
        for node in self.nodes.values():
            spec = self.registry.get(node.operation)
            unknown = set(node.inputs) - set(spec.input_types)
            if unknown:
                raise GeometryError(f"Node {node.node_id!r} has unknown input sockets: {sorted(unknown)}.")
            if require_complete:
                missing = [key for key in spec.required_inputs if key not in node.inputs]
                if missing:
                    raise GeometryError(f"Node {node.node_id!r} is missing required inputs: {missing}.")
            for key, value in node.inputs.items():
                if isinstance(value, SocketRef):
                    if value.node_id not in self.nodes:
                        raise GeometryError(f"Node {node.node_id!r} references missing node {value.node_id!r}.")
                    source_spec = self.registry.get(self.nodes[value.node_id].operation)
                    expected = spec.input_types[key]
                    if expected == "mesh" and source_spec.output_type != "mesh":
                        raise GeometryError(f"Input {key!r} on {node.node_id!r} requires a mesh.")
                else:
                    _check_socket_value(value, spec.input_types[key], key)
        state = {}
        def visit(node_id):
            status = state.get(node_id, 0)
            if status == 1:
                raise GeometryError("Procedural graph contains a dependency cycle.")
            if status == 2:
                return
            state[node_id] = 1
            for value in self.nodes[node_id].inputs.values():
                if isinstance(value, SocketRef):
                    visit(value.node_id)
            state[node_id] = 2
        for node_id in self.nodes:
            visit(node_id)
        return True

    def evaluation_order(self, output_node=None):
        self.validate(output_node=output_node)
        ordered = []
        visited = set()
        def visit(node_id):
            if node_id in visited:
                return
            visited.add(node_id)
            for value in self.nodes[node_id].inputs.values():
                if isinstance(value, SocketRef):
                    visit(value.node_id)
            ordered.append(node_id)
        targets = list(self.nodes) if output_node is None else [output_node]
        for target in targets:
            visit(target)
        return tuple(ordered)

    def evaluate(self, output_node, *, use_cache=True):
        """Evaluate a graph with one defensive copy at each ownership boundary."""
        self.validate(output_node=output_node)
        computed = {}

        def evaluate_node(node_id):
            if node_id in computed:
                return computed[node_id]

            node = self.nodes[node_id]
            spec = self.registry.get(node.operation)
            resolved = {}
            for key, value in node.inputs.items():
                resolved[key] = (
                    deepcopy(evaluate_node(value.node_id))
                    if isinstance(value, SocketRef)
                    else deepcopy(value)
                )

            cache_key = _digest_value({
                "operation": spec.name,
                "parameters": node.parameters,
                "inputs": resolved,
            })
            cached = self.cache.get(cache_key) if use_cache else None
            if cached is not None:
                result = cached
            else:
                result = spec.evaluator(deepcopy(node.parameters), resolved)
                if use_cache:
                    self.cache.put(cache_key, result)

            # Keep internal graph results owned by this evaluation; callers receive
            # a single defensive copy after the requested output is complete.
            computed[node_id] = result
            return result

        return deepcopy(evaluate_node(output_node))

    def to_dict(self):
        self.validate(require_complete=False)
        nodes = []
        for node in self.nodes.values():
            inputs = {}
            for key, value in node.inputs.items():
                inputs[key] = ({"__socket_ref__": value.node_id, "socket": value.socket}
                               if isinstance(value, SocketRef) else value)
            nodes.append({
                "id": node.node_id,
                "operation": node.operation,
                "parameters": node.parameters,
                "inputs": inputs,
            })
        return {"name": self.name, "nodes": nodes}

    @classmethod
    def from_dict(cls, payload, *, registry=None, cache=None):
        if not isinstance(payload, Mapping) or not isinstance(payload.get("nodes"), list):
            raise GeometryError("Graph project data must contain a nodes list.")
        graph = cls(payload.get("name", "HallsForge Graph"), registry=registry, cache=cache)
        records = []
        for raw in payload["nodes"]:
            if not isinstance(raw, Mapping):
                raise GeometryError("Graph node records must be objects.")
            node_id = raw.get("id")
            operation = raw.get("operation")
            parameters = raw.get("parameters", {})
            inputs = raw.get("inputs", {})
            if not isinstance(parameters, Mapping) or not isinstance(inputs, Mapping):
                raise GeometryError("Node parameters and inputs must be objects.")
            graph.add_node(operation, node_id=node_id, **deepcopy(dict(parameters)))
            records.append((node_id, dict(inputs)))
        # Create every node before restoring links so forward references are valid.
        for node_id, inputs in records:
            for key, value in inputs.items():
                if isinstance(value, Mapping) and "__socket_ref__" in value:
                    graph.connect(value["__socket_ref__"], node_id, key,
                                  source_socket=value.get("socket", "geometry"))
                else:
                    graph.set_input(node_id, key, value)
        graph.validate(require_complete=False)
        return graph


def _check_socket_value(value, expected, label):
    if expected == "mesh" and not isinstance(value, Mesh):
        raise GeometryError(f"Input socket {label!r} requires a HallsForge Mesh.")
    if expected == "geometry" and not (
        isinstance(value, Mesh)
        or callable(getattr(value, "to_mesh", None))
        or callable(getattr(value, "tessellate", None))
        or callable(getattr(value, "sample", None))
    ):
        raise GeometryError(
            f"Input socket {label!r} requires a supported HallsForge geometry object."
        )
    return True


def _register_builtins():
    from .booleans import boolean_mesh
    from .conversion import to_mesh
    from .editing import inset_faces
    from .finishing import polish_mesh
    from .modifiers import bevel_edges, subdivide_catmull_clark
    from .paths import loft
    from .primitives import cone, cylinder, plane, torus, uv_sphere
    from .quality import simplify_mesh, smooth_mesh
    from .retopology import project_to_surface, retopo_relax
    from .sculpt import sculpt_brush
    from .surface_detail import surface_relief, surface_grooves, surface_dents
    from .remesh import remesh_adaptive, remesh_quads, remesh_voxel
    from .transforms import transform_mesh

    def primitive(function):
        return lambda params, inputs: function(**params)
    def with_geometry(function):
        def run(params, inputs):
            if "geometry" not in inputs:
                raise GeometryError("Modifier operation requires a geometry input.")
            return function(inputs["geometry"], **params)
        return run

    for name, function in (
        ("primitive.cube", Mesh.cube),
        ("primitive.plane", plane),
        ("primitive.uv_sphere", uv_sphere),
        ("primitive.cylinder", cylinder),
        ("primitive.cone", cone),
        ("primitive.torus", torus),
    ):
        OPERATIONS.register(name, primitive(function), output_type="mesh")
    OPERATIONS.register(
        "geometry.loft", lambda params, inputs: loft(**params), output_type="mesh"
    )
    OPERATIONS.register(
        "geometry.to_mesh",
        lambda params, inputs: to_mesh(inputs["geometry"], **params),
        required_inputs=("geometry",), input_types={"geometry": "geometry"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "geometry.boolean",
        lambda params, inputs: boolean_mesh(inputs["geometry"], inputs["other"], **params),
        required_inputs=("geometry", "other"),
        input_types={"geometry": "mesh", "other": "mesh"}, output_type="mesh",
    )
    OPERATIONS.register(
        "geometry.inset",
        lambda params, inputs: inset_faces(inputs["geometry"], **params),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.bevel", with_geometry(bevel_edges),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.polish", with_geometry(polish_mesh),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.surface_relief", with_geometry(surface_relief),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.surface_grooves", with_geometry(surface_grooves),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.surface_dents", with_geometry(surface_dents),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.subdivision",
        with_geometry(subdivide_catmull_clark),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.smooth",
        with_geometry(smooth_mesh),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.sculpt",
        with_geometry(sculpt_brush),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.simplify",
        with_geometry(simplify_mesh),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "geometry.retopo_project",
        lambda params, inputs: project_to_surface(inputs["geometry"], inputs["reference"], **params),
        required_inputs=("geometry", "reference"),
        input_types={"geometry": "mesh", "reference": "mesh"}, output_type="mesh",
    )
    OPERATIONS.register(
        "geometry.retopo_relax",
        lambda params, inputs: retopo_relax(inputs["geometry"], inputs["reference"], **params),
        required_inputs=("geometry", "reference"),
        input_types={"geometry": "mesh", "reference": "mesh"}, output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.remesh_adaptive",
        with_geometry(remesh_adaptive),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.remesh_voxel",
        with_geometry(remesh_voxel),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.remesh_quads",
        with_geometry(remesh_quads),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )
    OPERATIONS.register(
        "modifier.transform",
        lambda params, inputs: transform_mesh(inputs["geometry"], params["matrix"]),
        required_inputs=("geometry",), input_types={"geometry": "mesh"},
        output_type="mesh",
    )


_register_builtins()


__all__ = [
    "EvaluationCache", "GeometryNode", "NodeGraph", "OPERATIONS",
    "OperationRegistry", "OperationSpec", "SocketRef", "register_operation",
]
