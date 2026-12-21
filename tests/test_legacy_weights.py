"""Old-format PyTorch weights (pre-1.6, non-zip): PyTorch 2.16 refuses them, so SubGen swaps in the safetensors copy
that Hugging Face's conversion bot published as a pull request on the model."""

from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest

from subgen import models, pipeline
from subgen.models import LegacyWeightsError, legacy_weight_files, replace_legacy_weights

LEGACY = b"\x80\x02\x8a\x0a" + b"x" * 60  # a pickle, as torch.save wrote before 1.6
ZIP = models.ZIP_MAGIC + b"y" * 60  # the current zip format


def write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


class TestDetection:
    def test_old_format_is_found(self, tmp_path):
        old = write(tmp_path / "pytorch_model.bin", LEGACY)
        assert legacy_weight_files(tmp_path) == [old]

    def test_zip_format_is_fine(self, tmp_path):
        write(tmp_path / "pytorch_model.bin", ZIP)
        assert legacy_weight_files(tmp_path) == []

    def test_safetensors_next_to_it_is_used_instead(self, tmp_path):
        write(tmp_path / "pytorch_model.bin", LEGACY)
        write(tmp_path / "model.safetensors", b"{}")
        assert legacy_weight_files(tmp_path) == []


class FakeHub:
    """Hugging Face API stand-in: main plus conversion pull requests, each with its file hashes."""

    def __init__(self, main: dict[str, str], pulls: dict[int, dict[str, str]], author: str = "SFconvertbot"):
        self.main, self.pulls, self.author, self.fetched = main, pulls, author, []

    def model_info(self, repo_id, revision=None, files_metadata=False):
        files = self.main if revision is None else self.pulls[int(revision.rsplit("/", 1)[1])]
        return SimpleNamespace(siblings=[
            SimpleNamespace(rfilename=name, lfs=SimpleNamespace(sha256=digest) if digest else None)
            for name, digest in files.items()
        ])

    def get_repo_discussions(self, repo_id, author=None, discussion_type=None, discussion_status=None):
        assert (author, discussion_type, discussion_status) == ("SFconvertbot", "pull_request", "open")
        return [SimpleNamespace(num=num, git_reference=f"refs/pr/{num}") for num in self.pulls]

    def list_repo_files(self, repo_id, revision=None):
        return list(self.pulls[int(revision.rsplit("/", 1)[1])])

    def download(self, repo_id, filename, revision=None, local_dir=None):
        self.fetched.append((filename, revision))
        target = Path(local_dir) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"safetensors from " + revision.encode())
        return str(target)


@pytest.fixture
def hub(monkeypatch):
    def install(fake: FakeHub) -> FakeHub:
        monkeypatch.setattr("huggingface_hub.HfApi", lambda: fake)
        monkeypatch.setattr("huggingface_hub.hf_hub_download", fake.download)
        return fake
    return install


class TestReplace:
    def test_newest_matching_conversion_replaces_the_old_file(self, tmp_path, hub):
        fake = hub(FakeHub(
            main={"config.json": None, "pytorch_model.bin": "w1"},
            pulls={
                2: {"pytorch_model.bin": "w1", "model.safetensors": "s-old"},
                9: {"pytorch_model.bin": "w1", "model.safetensors": "s-new"},
            },
        ))
        write(tmp_path / "config.json", b"{}")
        write(tmp_path / "pytorch_model.bin", LEGACY)
        assert replace_legacy_weights("Helsinki-NLP/opus-mt-en-fr", tmp_path) is True
        assert fake.fetched == [("model.safetensors", "refs/pr/9")]
        assert (tmp_path / "model.safetensors").read_bytes() == b"safetensors from refs/pr/9"
        assert not (tmp_path / "pytorch_model.bin").exists()
        assert sorted(p.name for p in tmp_path.iterdir()) == ["config.json", "model.safetensors"]

    def test_a_conversion_of_other_weights_is_skipped(self, tmp_path, hub):
        fake = hub(FakeHub(
            main={"pytorch_model.bin": "w2"},
            pulls={
                5: {"pytorch_model.bin": "w1", "model.safetensors": "s-of-w1"},  # made before main changed
                3: {"pytorch_model.bin": "w2", "model.safetensors": "s-of-w2"},
            },
        ))
        write(tmp_path / "pytorch_model.bin", LEGACY)
        replace_legacy_weights("owner/model", tmp_path)
        assert fake.fetched == [("model.safetensors", "refs/pr/3")]

    def test_sharded_conversion_brings_its_index(self, tmp_path, hub):
        fake = hub(FakeHub(
            main={"pytorch_model.bin": "w1"},
            pulls={4: {"pytorch_model.bin": "w1", "model-00001-of-00002.safetensors": "a",
                       "model-00002-of-00002.safetensors": "b", "model.safetensors.index.json": None}},
        ))
        write(tmp_path / "pytorch_model.bin", LEGACY)
        replace_legacy_weights("owner/model", tmp_path)
        assert [name for name, _ in fake.fetched] == [
            "model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors", "model.safetensors.index.json",
        ]

    def test_no_conversion_is_a_clear_error_and_keeps_the_files(self, tmp_path, hub):
        hub(FakeHub(main={"pytorch_model.bin": "w1"}, pulls={}))
        old = write(tmp_path / "pytorch_model.bin", LEGACY)
        with pytest.raises(LegacyWeightsError, match="NLLB-200 or M2M100"):
            replace_legacy_weights("owner/model", tmp_path)
        assert old.exists()

    def test_a_failed_fetch_keeps_the_old_file(self, tmp_path, hub, monkeypatch):
        hub(FakeHub(main={"pytorch_model.bin": "w1"},
                    pulls={1: {"pytorch_model.bin": "w1", "model.safetensors": "s"}}))
        monkeypatch.setattr("huggingface_hub.hf_hub_download", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
        old = write(tmp_path / "pytorch_model.bin", LEGACY)
        with pytest.raises(OSError):
            replace_legacy_weights("owner/model", tmp_path)
        assert old.exists() and not (tmp_path / "model.safetensors").exists()
        assert not (tmp_path / ".safetensors-download").exists()

    def test_nothing_to_do_needs_no_network(self, tmp_path, monkeypatch):
        monkeypatch.setattr("huggingface_hub.HfApi", lambda: pytest.fail("no network needed"))
        write(tmp_path / "pytorch_model.bin", ZIP)
        assert replace_legacy_weights("facebook/nllb-200-distilled-600M", tmp_path) is False


class TestInstalledModels:
    """A model installed before the update is converted when a job first loads it."""

    @pytest.fixture
    def installed(self, monkeypatch, tmp_path):
        write(tmp_path / "config.json", b"{}")
        write(tmp_path / "pytorch_model.bin", LEGACY)
        monkeypatch.setattr(pipeline, "translation_model_dir", lambda name: tmp_path)
        monkeypatch.setattr(pipeline, "HuggingFaceTranslator", lambda path, device, batch: ("loaded", path))
        return tmp_path

    values: ClassVar[dict] = {"translation_provider": "huggingface", "translation_model": "Helsinki-NLP/opus-mt-mul-en",
                              "translation_batch_size": 8}

    def test_converted_then_loaded(self, installed, hub):
        hub(FakeHub(main={"pytorch_model.bin": "w1"},
                    pulls={14: {"pytorch_model.bin": "w1", "model.safetensors": "s"}}))
        assert pipeline.Engine().load_translator(self.values) == ("loaded", str(installed))
        assert (installed / "model.safetensors").exists()

    def test_offline_says_what_to_do(self, installed, monkeypatch):
        def offline():
            raise OSError("Name or service not known")
        monkeypatch.setattr("huggingface_hub.HfApi", offline)
        with pytest.raises(RuntimeError, match="download its safetensors copy from Hugging Face once"):
            pipeline.Engine().load_translator(self.values)


def test_a_new_download_gets_the_safetensors_copy(monkeypatch, tmp_path, hub):
    monkeypatch.setattr(models, "get_settings", lambda: SimpleNamespace(model_dir=tmp_path))
    monkeypatch.setattr(models, "_plan", lambda repo: (None, 1000))
    monkeypatch.setattr(models, "require_space", lambda *a: None)

    def snapshot(repo_id, local_dir, ignore_patterns):
        write(Path(local_dir) / "config.json", b"{}")
        write(Path(local_dir) / "pytorch_model.bin", LEGACY)
    monkeypatch.setattr("huggingface_hub.snapshot_download", snapshot)
    hub(FakeHub(main={"pytorch_model.bin": "w1"}, pulls={9: {"pytorch_model.bin": "w1", "model.safetensors": "s"}}))
    item = models.Download(id="d1", kind="translation", repo_id="Helsinki-NLP/opus-mt-en-fr")
    models._download(item)
    assert item.status == "completed", item.error
    installed = tmp_path / "translation" / "Helsinki-NLP" / "opus-mt-en-fr"
    assert sorted(p.name for p in installed.iterdir()) == ["config.json", "model.safetensors"]


def test_a_download_without_a_conversion_fails_with_the_reason(monkeypatch, tmp_path, hub):
    monkeypatch.setattr(models, "get_settings", lambda: SimpleNamespace(model_dir=tmp_path))
    monkeypatch.setattr(models, "_plan", lambda repo: (None, 1000))
    monkeypatch.setattr(models, "require_space", lambda *a: None)
    monkeypatch.setattr("huggingface_hub.snapshot_download",
                        lambda repo_id, local_dir, ignore_patterns: write(Path(local_dir) / "config.json", b"{}")
                        and write(Path(local_dir) / "pytorch_model.bin", LEGACY))
    hub(FakeHub(main={"pytorch_model.bin": "w1"}, pulls={}))
    item = models.Download(id="d2", kind="translation", repo_id="owner/old-model")
    models._download(item)
    assert item.status == "failed" and "old file format" in item.error
    assert not (tmp_path / "translation" / "owner").exists()
