"""Hierarchical scene graph with shared-mesh instances and world transforms."""
from copy import deepcopy
import hashlib

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .transforms import identity_matrix, validate_transform


def _mesh_fingerprint(mesh: Mesh) -> bytes:
    """Hash every geometry and attribute domain without lossy quantisation."""
    digest = hashlib.blake2b(digest_size=32)

    def add_array(label, values):
        digest.update(label.encode("utf-8") + b"\\0")
        if values is None:
            digest.update(b"NONE")
            return
        array = np.asarray(values)
        digest.update(array.dtype.str.encode("ascii"))
        digest.update(repr(array.shape).encode("ascii"))
        digest.update(array.tobytes(order="C"))

    add_array("vertices", mesh.vertices)
    digest.update(repr(mesh.faces).encode("ascii"))
    add_array("uvs", mesh.uvs)
    add_array("corner_uvs", mesh.corner_uvs)
    for domain_name, domain in (
        ("vertex", mesh.vertex_attributes),
        ("face", mesh.face_attributes),
        ("corner", mesh.corner_attributes),
    ):
        digest.update(domain_name.encode("ascii") + b"\\0")
        for name in sorted(domain):
            digest.update(name.encode("utf-8") + b"\\0")
            add_array(domain_name + ":" + name, domain[name])
    return digest.digest()


def _same_array(left, right):
    if left is None or right is None:
        return left is None and right is None
    return (
        left.dtype == right.dtype
        and left.shape == right.shape
        and np.array_equal(left, right)
    )


def _same_mesh_data(left: Mesh, right: Mesh) -> bool:
    """Confirm exact equality after hashing, including data-domain dtypes."""
    if left.faces != right.faces:
        return False
    for name in ("vertices", "uvs", "corner_uvs"):
        if not _same_array(getattr(left, name), getattr(right, name)):
            return False
    for name in ("vertex_attributes", "face_attributes", "corner_attributes"):
        a, b = getattr(left, name), getattr(right, name)
        if a.keys() != b.keys():
            return False
        if any(not _same_array(a[key], b[key]) for key in a):
            return False
    return True


class SceneNode:
    def __init__(self,name="Node",mesh: Mesh | None=None,transform=None,*,material=None):
        from .materials import Material
        if not isinstance(name,str) or not name.strip():
            raise GeometryError("Scene node name must be a non-empty string.")
        if mesh is not None and not isinstance(mesh,Mesh):
            raise TypeError("Scene node mesh must be a HallsForge Mesh or None.")
        if material is not None and not isinstance(material,Material):
            raise TypeError("Scene node material must be a HallsForge Material or None.")
        self.name=name
        self.mesh=mesh
        self.material=material
        self.local_transform=validate_transform(identity_matrix() if transform is None else transform)
        self.parent: SceneNode | None=None
        self.children: list[SceneNode]=[]
        self.instance_source: SceneNode | None=None

    @property
    def is_instance(self):
        return self.instance_source is not None

    def create_instance(self,name="Instance",transform=None):
        """Create a new node sharing this node's exact Mesh datablock."""
        if self.mesh is None:
            raise GeometryError("Only a mesh-bearing scene node can be instanced.")
        instance=SceneNode(name,self.mesh,transform,material=self.material)
        instance.instance_source=self
        return instance

    def add_instance(self,name="Instance",transform=None):
        """Create and parent a shared-mesh instance beneath this node."""
        return self.add_child(self.create_instance(name,transform))

    def add_child(self,child: "SceneNode"):
        if not isinstance(child,SceneNode):
            raise TypeError("Scene children must be SceneNode instances.")
        if child is self:
            raise GeometryError("A scene node cannot parent itself.")
        ancestor: SceneNode | None=self
        while ancestor is not None:
            if ancestor is child:
                raise GeometryError("Scene graph cannot contain a parent cycle.")
            ancestor=ancestor.parent
        if any(sibling is not child and sibling.name==child.name for sibling in self.children):
            raise GeometryError(f"Sibling node name {child.name!r} is already in use.")
        if child.parent is self:
            return child
        if child.parent is not None:
            child.parent.remove_child(child)
        self.children.append(child)
        child.parent=self
        return child

    def remove_child(self,child: "SceneNode"):
        if child not in self.children:
            raise GeometryError("Node is not a child of this parent.")
        self.children.remove(child)
        child.parent=None
        return child

    @property
    def world_transform(self):
        if self.parent is None:
            return self.local_transform.copy()
        return self.parent.world_transform @ self.local_transform

    def traverse(self):
        yield self
        for child in self.children:
            yield from child.traverse()


class Scene:
    def __init__(self,name="HallsForge Scene",*,share_identical_meshes=False):
        if not isinstance(share_identical_meshes,bool):
            raise GeometryError("share_identical_meshes must be boolean.")
        self.root=SceneNode(name)
        self.share_identical_meshes=share_identical_meshes
        self._mesh_pool: dict[bytes,list[Mesh]]={}
        self._uv_mesh_cache: dict[bytes,Mesh]={}
        self._box_mesh_cache: dict[tuple,Mesh]={}

    def intern_mesh(self,mesh: Mesh):
        """Reuse an exactly matching mesh datablock when sharing is enabled.

        Positions, topology, UVs and every vertex/face/corner attribute must
        match exactly. No welding, quantisation, simplification or data loss
        is performed.
        """
        if not isinstance(mesh,Mesh):
            raise TypeError("intern_mesh expects a HallsForge Mesh.")
        if not self.share_identical_meshes:
            return mesh
        key=_mesh_fingerprint(mesh)
        for existing in self._mesh_pool.get(key,()):
            if _same_mesh_data(existing,mesh):
                return existing
        self._mesh_pool.setdefault(key,[]).append(mesh)
        return mesh

    def make_mesh_unique(self,node: SceneNode):
        """Detach one node from shared geometry so it can be edited independently."""
        if not isinstance(node,SceneNode) or node not in set(self.traverse()):
            raise GeometryError("Node must belong to this scene.")
        if node.mesh is None:
            raise GeometryError("Node has no mesh to make unique.")
        previous=node.mesh
        unique=deepcopy(previous)
        node.mesh=unique
        node.instance_source=None
        # Release an orphaned pooled datablock after its final node detaches.
        if not any(current.mesh is previous for current in self.traverse()):
            key=_mesh_fingerprint(previous)
            bucket=self._mesh_pool.get(key,[])
            remaining=[candidate for candidate in bucket if candidate is not previous]
            if remaining:
                self._mesh_pool[key]=remaining
            else:
                self._mesh_pool.pop(key,None)
            # The UV cache points at the mapped datablock too; release its
            # final reference when the last component detaches.
            for cache in (self._uv_mesh_cache, self._box_mesh_cache):
                for cache_key, cached_mesh in list(cache.items()):
                    if cached_mesh is previous:
                        del cache[cache_key]
        return unique

    def add(self,node: SceneNode,parent: SceneNode | None=None):
        target_parent=self.root if parent is None else parent
        added=target_parent.add_child(node)
        if self.share_identical_meshes:
            for current in added.traverse():
                if current.mesh is not None:
                    current.mesh=self.intern_mesh(current.mesh)
        return added

    def add_instance(self,source: SceneNode,parent: SceneNode | None=None,
                     name=None,transform=None):
        """Add a node that shares its source node's mesh datablock."""
        if not isinstance(source,SceneNode) or source.mesh is None:
            raise GeometryError("Instance source must be a mesh-bearing SceneNode.")
        target_parent=self.root if parent is None else parent
        if target_parent not in set(self.traverse()) and target_parent is not self.root:
            raise GeometryError("Instance parent must belong to this scene.")
        label=name or f"{source.name} Instance"
        return self.add(source.create_instance(label,transform),target_parent)

    def traverse(self):
        for child in self.root.children:
            yield from child.traverse()

    def mesh_instances(self):
        for node in self.traverse():
            if node.mesh is not None:
                yield node,node.world_transform
