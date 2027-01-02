import hashlib
import io
import json
import zipfile

import pytest

from server.gateway.texture_bundles import validate_texture_bundle


def _png_bytes(color=(140, 90, 45)):
    from PIL import Image
    output = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(output, format="PNG")
    return output.getvalue()


def _bundle(*, filename="textures/" + "a" * 32 + "/texture.png", image=None, extra=None, map_type="Albedo / Base Color"):
    image = image if image is not None else _png_bytes()
    texture_id = "a" * 32
    manifest = {
        "schema_version": 1,
        "textures": [{
            "id": texture_id,
            "name": "Oak base",
            "file_name": filename,
            "mime_type": "image/png",
            "sha256": hashlib.sha256(image).hexdigest(),
            "map_group": "Oak",
            "map_type": map_type,
            "normal_y": "opengl",
            "enabled": True,
        }],
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(filename, image)
        archive.writestr("manifest.json", json.dumps(manifest))
        if extra:
            archive.writestr(extra[0], extra[1])
    return stream.getvalue()


def test_gateway_validates_short_lived_texture_bundle_and_manifest():
    payload = _bundle()
    manifest = validate_texture_bundle(payload)
    assert manifest["schema_version"] == 1
    assert manifest["textures"][0]["map_group"] == "Oak"


@pytest.mark.parametrize("filename", [
    "../texture.png",
    "/tmp/texture.png",
    "textures/" + "b" * 32 + "/texture.png",
    "textures/" + "a" * 32 + "/../texture.png",
])

def test_gateway_rejects_texture_map_types_outside_the_six_supported_groups():
    with pytest.raises(ValueError, match="Unsupported texture map type"):
        validate_texture_bundle(_bundle(map_type="ORM"))

def test_gateway_rejects_unsafe_or_mismatched_texture_paths(filename):
    with pytest.raises(ValueError):
        validate_texture_bundle(_bundle(filename=filename))


def test_gateway_rejects_corrupted_texture_checksum():
    payload = _bundle(image=_png_bytes((30, 90, 180)))
    with zipfile.ZipFile(io.BytesIO(payload), "r") as archive:
        manifest = json.loads(archive.read("manifest.json"))
        image = archive.read(manifest["textures"][0]["file_name"])
    manifest["textures"][0]["sha256"] = hashlib.sha256(b"other").hexdigest()
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(manifest["textures"][0]["file_name"], image)
        archive.writestr("manifest.json", json.dumps(manifest))
    with pytest.raises(ValueError, match="checksum"):
        validate_texture_bundle(stream.getvalue())


def test_gateway_rejects_unreferenced_files_in_texture_bundle():
    payload = _bundle(extra=("textures/unreferenced.bin", b"not a map"))
    with pytest.raises(ValueError, match="unreferenced"):
        validate_texture_bundle(payload)


def test_gateway_rejects_non_zip_payload():
    with pytest.raises(ValueError, match="valid ZIP"):
        validate_texture_bundle(b"not a texture zip")


def test_gateway_rejects_non_image_mime_and_invalid_image_signature():
    payload = _bundle(image=b"not-a-png")
    with pytest.raises(ValueError, match="signature"):
        validate_texture_bundle(payload)
