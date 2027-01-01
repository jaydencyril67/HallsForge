import numpy as np
import pytest

from hallsforge import (
    GeometryError, Mesh, pack_uv_islands, plane,
    uv_quality_report, unwrap_uv, validate_uv,
)


def test_uv_quality_report_measures_triangle_stretch():
    vertices=np.asarray([
        (0.0,0.0,0.0), (1.0,0.0,0.0),
        (1.0,1.0,0.0), (0.0,1.0,0.0),
    ])
    mesh=Mesh(
        vertices,[(0,1,2,3)],
        corner_uvs=np.asarray([
            (0.0,0.0), (2.0,0.0),
            (2.0,1.0), (0.0,1.0),
        ]),
    )
    report=uv_quality_report(mesh)
    assert report["triangle_count"]==2
    assert report["degenerate_uv_triangles"]==0
    assert report["stretch_ratio_min"]==pytest.approx(2.0)
    assert report["stretch_ratio_p95"]==pytest.approx(2.0)
    assert report["surface_area"]==pytest.approx(1.0)
    assert report["uv_area"]==pytest.approx(2.0)


def test_uv_overlap_detection_finds_stacked_disconnected_triangles():
    vertices=np.asarray([
        (0.0,0.0,0.0), (1.0,0.0,0.0), (0.0,1.0,0.0),
        (2.0,0.0,0.0), (3.0,0.0,0.0), (2.0,1.0,0.0),
    ])
    triangle_uv=np.asarray([
        (0.0,0.0), (1.0,0.0), (0.0,1.0),
        (0.0,0.0), (1.0,0.0), (0.0,1.0),
    ])
    mesh=Mesh(vertices,[(0,1,2),(3,4,5)],corner_uvs=triangle_uv)
    report=uv_quality_report(mesh,check_overlaps=True)
    assert report["overlap_pair_count"]==1
    with pytest.raises(GeometryError,match="overlapping"):
        validate_uv(mesh,check_overlaps=True)


def test_uv_atlas_packer_reserves_real_gutters_between_islands():
    vertices=np.asarray([
        (0,0,0),(0.4,0,0),(0.4,0.4,0),(0,0.4,0),
        (2,0,0),(2.4,0,0),(2.4,0.4,0),(2,0.4,0),
    ],dtype=float)
    one=np.asarray([(0,0),(0.4,0),(0.4,0.4),(0,0.4)],dtype=float)
    mesh=Mesh(vertices,[(0,1,2,3),(4,5,6,7)],
              corner_uvs=np.vstack((one,one)))
    packed=pack_uv_islands(mesh,padding=0.02,rotate=True)
    report=validate_uv(
        packed,check_overlaps=True,require_unit_square=True
    )
    assert report["island_count"]==2
    assert report["overlap_pair_count"]==0
    assert report["inside_unit_square"]
    assert report["uv_bounds"][0]>=0.02-1e-8
    assert report["uv_bounds"][1]>=0.02-1e-8
    assert report["uv_bounds"][2]<=0.98+1e-8
    assert report["uv_bounds"][3]<=0.98+1e-8


def test_uv_validation_rejects_degenerate_and_out_of_bounds_layouts():
    vertices=np.asarray([
        (0,0,0),(1,0,0),(0,1,0),
    ],dtype=float)
    degenerate=Mesh(
        vertices,[(0,1,2)],
        corner_uvs=np.asarray([(0,0),(0.5,0),(1,0)],dtype=float),
    )
    with pytest.raises(GeometryError,match="degenerate"):
        validate_uv(degenerate)

    outside=Mesh(
        vertices,[(0,1,2)],
        corner_uvs=np.asarray([(-0.1,0),(1.1,0),(0,1)],dtype=float),
    )
    with pytest.raises(GeometryError,match="unit square"):
        validate_uv(outside,require_unit_square=True)


def test_unwrap_preserves_geometry_and_produces_valid_uvs():
    source=plane(width=2.0,depth=1.0,segments=(8,4))
    result=unwrap_uv(source,padding=0.025)
    assert result.vertex_count==source.vertex_count
    assert result.face_count==source.face_count
    report=validate_uv(result,require_unit_square=True)
    assert report["degenerate_uv_triangles"]==0
    assert report["inside_unit_square"]


def test_uv_quality_report_uses_signed_2d_determinant_for_flipped_triangles():
    vertices=np.asarray([
        (0.0,0.0,0.0), (1.0,0.0,0.0), (0.0,1.0,0.0),
    ])
    flipped=Mesh(
        vertices,[(0,1,2)],
        corner_uvs=np.asarray([
            (0.0,0.0), (0.0,1.0), (1.0,0.0),
        ]),
    )
    report=uv_quality_report(flipped)
    assert report["triangle_count"]==1
    assert report["uv_area"]==pytest.approx(0.5)
    assert report["flipped_triangles"]==1
    assert report["degenerate_uv_triangles"]==0
