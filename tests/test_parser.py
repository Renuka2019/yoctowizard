from pathlib import Path

from yoctowizard.mapper import map_packages
from yoctowizard.xml_parser import parse_manifest


def test_parse_xml_sample():
    path = Path(__file__).resolve().parents[1] / "examples" / "sample-manifest.xml"
    manifest = parse_manifest(path)
    assert manifest.name == "SV_MCP10"
    assert [p.name for p in manifest.packages] == [
        "openssh-server",
        "nginx",
        "python3",
        "kernel",
        "perl-FileHandle",
    ]


def test_map_sample_xml():
    path = Path(__file__).resolve().parents[1] / "examples" / "sample-manifest.xml"
    result = map_packages(parse_manifest(path).packages)
    assert result.kernel_requested is True
    assert "openssh" in result.image_packages
    assert "nginx" in result.image_packages
    assert "python3" in result.image_packages
    assert "perl" in result.image_packages
    assert "kernel" not in result.image_packages
