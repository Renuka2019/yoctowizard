from pathlib import Path

from yoctowizard.studio_splash import ICON_PNG, SPLASH_PNG


def test_studio_launch_art_is_packaged():
    assert SPLASH_PNG.is_file()
    assert ICON_PNG.is_file()
    assert SPLASH_PNG.stat().st_size > 1000
    assert ICON_PNG.stat().st_size > 1000
    data = Path(__file__).resolve().parents[1] / "yoctowizard" / "data"
    assert (data / "rocket-studio-splash.png").is_file()
    assert (data / "rocket-studio-icon.png").is_file()
