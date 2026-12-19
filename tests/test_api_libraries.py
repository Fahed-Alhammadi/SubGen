from conftest import MEDIA_ROOT, make_file


def payload(path, **overrides):
    body = {"name": "Movies", "path": str(path), "languages": ["ar", "English"], "formats": ["srt", "VTT"]}
    body.update(overrides)
    return body


class TestLibraryCrud:
    def test_create_list_update_delete(self, auth_client, media_dir):
        response = auth_client.post("/api/libraries", json=payload(media_dir))
        assert response.status_code == 200, response.text
        library_id = response.json()["id"]

        (item,) = auth_client.get("/api/libraries").json()
        assert item["id"] == library_id
        assert item["path"] == str(media_dir)
        assert item["languages"] == ["ar", "en"]  # names normalised to codes
        assert item["formats"] == ["srt", "vtt"]
        assert item["enabled"] is True and item["media_count"] == 0
        assert item["jobs"] == {"queued": 0, "processing": 0, "completed": 0, "failed": 0, "cancelled": 0}

        update = payload(media_dir, name="Films", languages=["fr"], formats=["ass"], enabled=False)
        assert auth_client.put(f"/api/libraries/{library_id}", json=update).status_code == 200
        (item,) = auth_client.get("/api/libraries").json()
        assert (item["name"], item["languages"], item["formats"], item["enabled"]) == ("Films", ["fr"], ["ass"], False)

        assert auth_client.delete(f"/api/libraries/{library_id}").json() == {"ok": True}
        assert auth_client.get("/api/libraries").json() == []
        assert media_dir.is_dir()  # media folder untouched

    def test_studio_workspace_library_is_hidden(self, auth_client):
        assert auth_client.get("/api/libraries").json() == []

    def test_duplicate_name_or_path_conflicts(self, auth_client, media_dir):
        other = media_dir / "other"
        other.mkdir()
        assert auth_client.post("/api/libraries", json=payload(media_dir)).status_code == 200
        assert auth_client.post("/api/libraries", json=payload(other)).status_code == 409
        assert auth_client.post("/api/libraries", json=payload(media_dir, name="Other")).status_code == 409

    def test_path_outside_media_root_is_rejected(self, auth_client, tmp_path):
        response = auth_client.post("/api/libraries", json=payload(tmp_path))
        assert response.status_code in (403, 422)
        assert auth_client.get("/api/libraries").json() == []

    def test_traversal_out_of_media_root_is_rejected(self, auth_client, media_dir):
        response = auth_client.post("/api/libraries", json=payload(f"{media_dir}/../../.."))
        assert response.status_code in (403, 422)

    def test_symlink_escaping_media_root_is_rejected(self, auth_client, media_dir, tmp_path):
        (media_dir / "link").symlink_to(tmp_path, target_is_directory=True)
        response = auth_client.post("/api/libraries", json=payload(media_dir / "link"))
        assert response.status_code in (403, 422)

    def test_missing_directory_is_rejected(self, auth_client, media_dir):
        assert auth_client.post("/api/libraries", json=payload(media_dir / "nope")).status_code == 422

    def test_file_is_not_a_library(self, auth_client, media_dir):
        assert auth_client.post("/api/libraries", json=payload(make_file(media_dir / "a.mkv"))).status_code == 422

    def test_invalid_targets(self, auth_client, media_dir):
        assert auth_client.post("/api/libraries", json=payload(media_dir, formats=["txt"])).status_code == 422
        assert auth_client.post("/api/libraries", json=payload(media_dir, formats=[])).status_code == 422
        assert auth_client.post("/api/libraries", json=payload(media_dir, languages=["  "])).status_code == 422
        assert auth_client.post("/api/libraries", json=payload(media_dir, languages=["e n!"])).status_code == 422
        assert auth_client.post("/api/libraries", json=payload(media_dir, name="  ")).status_code == 422

    def test_unknown_or_system_library_is_404(self, auth_client, media_dir, db):
        from subgen.db import Library

        assert auth_client.delete("/api/libraries/9999").status_code == 404
        system = db.query(Library).filter(Library.system.is_(True)).one()
        assert auth_client.delete(f"/api/libraries/{system.id}").status_code == 404
        assert auth_client.put(f"/api/libraries/{system.id}", json=payload(media_dir)).status_code == 404

    def test_scan_endpoints(self, auth_client, media_dir):
        make_file(media_dir / "Movie.mkv")
        library_id = auth_client.post("/api/libraries", json=payload(media_dir)).json()["id"]
        assert auth_client.post(f"/api/libraries/{library_id}/scan").json() == {
            "found": 1, "queued": 4, "skipped": 0, "pruned": 0,
        }
        result = auth_client.post("/api/libraries/scan").json()
        assert result == {"found": 1, "queued": 0, "skipped": 0, "pruned": 0, "errors": []}
        (item,) = auth_client.get("/api/libraries").json()
        assert item["media_count"] == 1 and item["jobs"]["queued"] == 4 and item["last_scan_at"]

    def test_scan_all_reports_broken_library(self, auth_client, media_dir):
        broken = media_dir / "broken"
        broken.mkdir()
        auth_client.post("/api/libraries", json=payload(broken, name="Broken"))
        broken.rmdir()
        result = auth_client.post("/api/libraries/scan").json()
        assert len(result["errors"]) == 1 and result["errors"][0].startswith("Broken:")


class TestBrowse:
    def test_root_listing(self, auth_client, media_dir):
        (media_dir / "Movies").mkdir()
        response = auth_client.get("/api/browse").json()
        assert response["path"] == str(MEDIA_ROOT) and response["root"] == str(MEDIA_ROOT)
        assert response["parent"] is None
        assert {"name": media_dir.name, "path": str(media_dir)} in response["dirs"]

    def test_subfolder_listing_hides_dotfolders_and_files(self, auth_client, media_dir):
        for name in ("b", "A", ".hidden"):
            (media_dir / name).mkdir()
        make_file(media_dir / "file.mkv")
        response = auth_client.get("/api/browse", params={"path": str(media_dir)}).json()
        assert response["parent"] == str(MEDIA_ROOT)
        assert [d["name"] for d in response["dirs"]] == ["A", "b"]

    def test_outside_media_root_is_forbidden(self, auth_client, media_dir, tmp_path):
        for path in ("/", str(tmp_path), f"{media_dir}/../..", str(MEDIA_ROOT.parent)):
            assert auth_client.get("/api/browse", params={"path": path}).status_code == 403, path

    def test_symlink_out_of_root_is_forbidden(self, auth_client, media_dir, tmp_path):
        (media_dir / "link").symlink_to(tmp_path, target_is_directory=True)
        assert auth_client.get("/api/browse", params={"path": str(media_dir / "link")}).status_code == 403

    def test_missing_folder_is_404(self, auth_client, media_dir):
        assert auth_client.get("/api/browse", params={"path": str(media_dir / "nope")}).status_code == 404
