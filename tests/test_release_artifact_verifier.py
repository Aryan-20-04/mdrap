import pytest

from scripts import verify_release_artifacts


@pytest.mark.parametrize(
    "sdist_name",
    [
        "mdrap_contrib-{version}.tar.gz",
        "mdrap-contrib-{version}.tar.gz",
    ],
)
def test_build_finds_contrib_sdist_with_normalized_name(
    tmp_path, monkeypatch, sdist_name
):
    monkeypatch.setattr(verify_release_artifacts, "DIST", tmp_path)

    def fake_build(*args, **kwargs):
        version = verify_release_artifacts.VERSION
        (tmp_path / f"mdrap_contrib-{version}-py3-none-any.whl").touch()
        (tmp_path / sdist_name.format(version=version)).touch()

    monkeypatch.setattr(verify_release_artifacts.subprocess, "run", fake_build)

    wheel, sdist = verify_release_artifacts.build(tmp_path, "mdrap-contrib")

    assert wheel.name == (
        f"mdrap_contrib-{verify_release_artifacts.VERSION}-py3-none-any.whl"
    )
    assert sdist.name == sdist_name.format(version=verify_release_artifacts.VERSION)
