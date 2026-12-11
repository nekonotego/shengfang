import io
import os
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sfbuild  # noqa: E402


def _zip(names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, b"x")
    buf.seek(0)
    return zipfile.ZipFile(buf)


def test_extract_keeps_inside(tmp_path):
    sfbuild.safe_extract(_zip(["ja/a.wav", "manifest.csv"]), str(tmp_path / "out"))
    assert (tmp_path / "out" / "ja" / "a.wav").exists()


@pytest.mark.parametrize("bad", ["../evil.wav", "ja/../../evil.wav"])
def test_extract_refuses_escape(tmp_path, bad):
    with pytest.raises(sfbuild.Fail):
        sfbuild.safe_extract(_zip([bad]), str(tmp_path / "out"))
    assert not (tmp_path / "evil.wav").exists()


def test_no_app_message():
    with pytest.raises(sfbuild.Fail):
        sfbuild.find_app(1)
