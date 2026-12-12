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


def test_stale_files_only_from_old_manifest(tmp_path):
    out = tmp_path / "out"
    (out / "en").mkdir(parents=True)
    for f in ("en/a1.wav", "en/a2.wav", "en/a2.srt", "notes.txt"):
        (out / f).write_bytes(b"x")
    (out / "manifest.csv").write_text("id,file\na1,en/a1.wav\na2,en/a2.wav\n../x,../x.wav\n", encoding="utf-8")
    stale = sorted(os.path.relpath(f, out).replace(os.sep, "/") for f in sfbuild.stale_files(str(out), ["en/a1.wav"]))
    assert stale == ["en/a2.srt", "en/a2.wav"]          # 用户自己放的 notes.txt、路径越界的都不碰


def test_bad_preset_and_lufs_rejected():
    for argv in (["x", "--preset", "nope"], ["x", "--lufs", "-99"]):
        with pytest.raises(SystemExit) as e:
            sfbuild.main(argv)
        assert e.value.code == 2
    assert sfbuild.main.__module__ == "sfbuild"
