"""About screen: SubGen's own license text and the third-party notices it ships."""

from pathlib import Path

from subgen import licenses

ROOT = Path(__file__).resolve().parent.parent


def test_bundled_license_matches_the_repository():
    # The About screen shows static/legal/LICENSE.txt; it must stay the same as LICENSE.
    assert licenses.own_license() == (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_static_license_is_served(client):
    response = client.get("/static/legal/LICENSE.txt")
    assert response.status_code == 200 and "MIT License" in response.text


def test_license_api_needs_sign_in(client):
    assert client.get("/api/licenses").status_code == 401
    assert client.get("/api/licenses/fastapi").status_code == 401


def test_third_party_list_has_fonts_and_packages(auth_client):
    data = auth_client.get("/api/licenses").json()
    assert [f["name"] for f in data["fonts"]] == ["Atkinson Hyperlegible Next", "Atkinson Hyperlegible Mono"]
    for font in data["fonts"]:
        assert auth_client.get(font["url"]).status_code == 200
    by_id = {p["id"]: p for p in data["packages"]}
    assert "fastapi" in by_id and by_id["fastapi"]["version"]
    assert "MIT" in by_id["fastapi"]["license"]
    assert "subgen" not in by_id  # SubGen itself has its own row
    names = [p["name"].lower() for p in data["packages"]]
    assert names == sorted(names)


def test_package_text_is_its_license_file(auth_client):
    response = auth_client.get("/api/licenses/fastapi")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    assert "Permission is hereby granted" in response.text


def test_package_names_are_normalized(auth_client):
    assert auth_client.get("/api/licenses/Pydantic_Settings").status_code == 200


def test_unknown_package_is_404(auth_client):
    assert auth_client.get("/api/licenses/no-such-package").status_code == 404
    assert auth_client.get("/api/licenses/..%2F..%2Fetc%2Fpasswd").status_code == 404
