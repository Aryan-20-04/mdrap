from scripts import verify_release_artifacts


def test_build_finds_canonically_named_contrib_sdist(tmp_path, monkeypatch):
    monkeypatch.setattr(verify_release_artifacts, "DIST", tmp_path)

    def fake_build(*args, **kwargs):
        version = verify_release_artifacts.VERSION
        (tmp_path / f"mdrap_contrib-{version}-py3-none-any.whl").touch()
        (tmp_path / f"mdrap_contrib-{version}.tar.gz").touch()

    monkeypatch.setattr(verify_release_artifacts.subprocess, "run", fake_build)

    wheel, sdist = verify_release_artifacts.build(tmp_path, "mdrap-contrib")

    assert wheel.name == (
        f"mdrap_contrib-{verify_release_artifacts.VERSION}-py3-none-any.whl"
    )
    assert sdist.name == f"mdrap_contrib-{verify_release_artifacts.VERSION}.tar.gz"
