"""Ordered, non-destructive geometry modifier stacks."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field

from .errors import GeometryError
from .graph import EvaluationCache, OPERATIONS, _digest_value
from .mesh import Mesh


@dataclass(slots=True)
class Modifier:
    operation: str
    parameters: dict = field(default_factory=dict)
    name: str | None = None
    enabled: bool = True


class ModifierStack:
    """Evaluate a sequence of registered mesh operations without mutating input."""
    def __init__(self, name="Modifier Stack", modifiers=None, *, cache=None):
        if not isinstance(name, str) or not name.strip():
            raise GeometryError("Modifier stack name must be a non-empty string.")
        self.name = name
        self.modifiers: list[Modifier] = []
        self.cache = cache or EvaluationCache()
        for modifier in modifiers or ():
            if isinstance(modifier, Modifier):
                self._append(modifier)
            elif isinstance(modifier, dict):
                self.add(modifier["operation"], name=modifier.get("name"),
                         enabled=modifier.get("enabled", True),
                         **modifier.get("parameters", {}))
            else:
                raise TypeError("Modifier entries must be Modifier or dictionary objects.")

    def _append(self, modifier):
        spec = OPERATIONS.get(modifier.operation)
        if not modifier.operation.startswith("modifier."):
            raise GeometryError("Modifier stacks accept only modifier.* operations.")
        if "geometry" not in spec.input_types or "geometry" not in spec.required_inputs:
            raise GeometryError(f"Operation {modifier.operation!r} is not a mesh modifier.")
        if not isinstance(modifier.enabled, bool):
            raise GeometryError("Modifier enabled state must be boolean.")
        self.modifiers.append(modifier)
        return modifier

    def add(self, operation, *, name=None, enabled=True, **parameters):
        return self._append(Modifier(operation, deepcopy(parameters), name, enabled))

    def remove(self, index):
        try:
            return self.modifiers.pop(index)
        except IndexError as exc:
            raise GeometryError(f"Modifier index {index} does not exist.") from exc

    def move(self, index, new_index):
        count = len(self.modifiers)
        if not 0 <= index < count or not 0 <= new_index < count:
            raise GeometryError("Modifier move indices are out of range.")
        modifier = self.modifiers.pop(index)
        self.modifiers.insert(new_index, modifier)
        return self

    def set_enabled(self, index, enabled):
        if not isinstance(enabled, bool):
            raise GeometryError("Modifier enabled state must be boolean.")
        try:
            self.modifiers[index].enabled = enabled
        except IndexError as exc:
            raise GeometryError(f"Modifier index {index} does not exist.") from exc
        return self

    def evaluate(self, mesh, *, use_cache=True):
        if not isinstance(mesh, Mesh):
            raise TypeError("ModifierStack.evaluate expects a HallsForge Mesh.")
        result = deepcopy(mesh)
        for modifier in self.modifiers:
            if not modifier.enabled:
                continue
            spec = OPERATIONS.get(modifier.operation)
            if "geometry" not in spec.required_inputs:
                raise GeometryError(f"Modifier {modifier.operation!r} has no geometry input.")
            key = _digest_value({
                "operation": modifier.operation,
                "parameters": modifier.parameters,
                "geometry": result,
            })
            cached = self.cache.get(key) if use_cache else None
            if cached is None:
                result = spec.evaluator(deepcopy(modifier.parameters), {"geometry": result})
                if not isinstance(result, Mesh):
                    raise GeometryError(f"Modifier {modifier.operation!r} did not return a Mesh.")
                if use_cache:
                    self.cache.put(key, result)
            else:
                result = cached
        return deepcopy(result)

    def to_dict(self):
        return {
            "name": self.name,
            "modifiers": [
                {"operation": item.operation, "parameters": deepcopy(item.parameters),
                 "name": item.name, "enabled": item.enabled}
                for item in self.modifiers
            ],
        }

    @classmethod
    def from_dict(cls, payload, *, cache=None):
        if not isinstance(payload, dict) or not isinstance(payload.get("modifiers"), list):
            raise GeometryError("Modifier stack data must contain a modifiers list.")
        stack = cls(payload.get("name", "Modifier Stack"), cache=cache)
        for item in payload["modifiers"]:
            if not isinstance(item, dict):
                raise GeometryError("Modifier records must be objects.")
            stack.add(item["operation"], name=item.get("name"),
                      enabled=item.get("enabled", True), **item.get("parameters", {}))
        return stack


__all__ = ["Modifier", "ModifierStack"]
