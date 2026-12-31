"""Hierarchical scene graph with shared-mesh instances and world transforms."""
from .errors import GeometryError
from .mesh import Mesh
from .transforms import identity_matrix, validate_transform


class SceneNode:
    def __init__(self,name="Node",mesh: Mesh | None=None,transform=None):
        if not isinstance(name,str) or not name.strip():
            raise GeometryError("Scene node name must be a non-empty string.")
        if mesh is not None and not isinstance(mesh,Mesh):
            raise TypeError("Scene node mesh must be a HallsForge Mesh or None.")
        self.name=name
        self.mesh=mesh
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
        instance=SceneNode(name,self.mesh,transform)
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
    def __init__(self,name="HallsForge Scene"):
        self.root=SceneNode(name)

    def add(self,node: SceneNode,parent: SceneNode | None=None):
        return (self.root if parent is None else parent).add_child(node)

    def add_instance(self,source: SceneNode,parent: SceneNode | None=None,
                     name=None,transform=None):
        """Add a node that shares its source node's mesh datablock."""
        if not isinstance(source,SceneNode) or source.mesh is None:
            raise GeometryError("Instance source must be a mesh-bearing SceneNode.")
        target_parent=self.root if parent is None else parent
        if target_parent not in set(self.traverse()) and target_parent is not self.root:
            raise GeometryError("Instance parent must belong to this scene.")
        label=name or f"{source.name} Instance"
        return target_parent.add_child(source.create_instance(label,transform))

    def traverse(self):
        for child in self.root.children:
            yield from child.traverse()

    def mesh_instances(self):
        for node in self.traverse():
            if node.mesh is not None:
                yield node,node.world_transform
