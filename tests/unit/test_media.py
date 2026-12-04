from nexora.session import media

XRANDR = """Screen 0: minimum 320 x 200, current 1920 x 1080, maximum 16384 x 16384
HDMI-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 509mm x 286mm
   1920x1080     60.00*+  50.00    59.94
   1280x720      60.00    50.00
   1024x768      60.00
VGA-1 disconnected (normal left inverted right x axis y axis)
DVI-D-1 connected 1280x1024+1920+0 (normal) 376mm x 301mm
   1280x1024     60.02*+  75.02
"""


def test_parse_xrandr():
    outs = media.parse_xrandr(XRANDR)
    assert [o["name"] for o in outs] == ["HDMI-1", "DVI-D-1"]
    assert outs[0]["primary"] and outs[0]["current"] == "1920x1080"
    assert outs[0]["modes"] == ["1920x1080", "1280x720", "1024x768"]
    assert outs[0]["rates"]["1920x1080"][0] == "60.00"
    assert not outs[1]["primary"] and outs[1]["current"] == "1280x1024"


def test_parse_wpctl():
    assert media.parse_wpctl_volume("Volume: 0.45\n") == {"volume": 45, "muted": False}
    assert media.parse_wpctl_volume("Volume: 1.00 [MUTED]\n") == {"volume": 100, "muted": True}
    assert media.parse_wpctl_inspect('  * node.description = "Built-in Audio Analog Stereo"\n') == "Built-in Audio Analog Stereo"


def test_set_display_rejects_injection():
    import pytest
    with pytest.raises(media.MediaError):
        media.set_display("HDMI-1; rm -rf /", "1920x1080")
    with pytest.raises(media.MediaError):
        media.set_display("HDMI-1", "--fb 1x1")


def test_set_audio_bounds():
    import pytest
    with pytest.raises(media.MediaError):
        media.set_audio(volume=500)
