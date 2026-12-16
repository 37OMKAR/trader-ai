"""Voice / avatar engines must report honestly what they produced."""

import shutil

import pytest

from services.voice_engine.avatar_engine import TalkingAvatarEngine
from services.voice_engine.tts_engine import KokoroTTSEngine


@pytest.mark.anyio
async def test_tts_reports_engine_status():
    result = await KokoroTTSEngine().synthesize_briefing_audio("Good morning Dalal Street.", filename="t.mp3")
    assert result["status"] in ("SUCCESS", "NOT_AVAILABLE")
    if result["status"] == "NOT_AVAILABLE":
        assert result["file_path"] is None
    if result["status"] == "SUCCESS":
        assert result["file_path"]


@pytest.mark.anyio
async def test_avatar_without_inputs_is_not_faked(tmp_path):
    result = await TalkingAvatarEngine().generate_avatar_video(
        image_path=str(tmp_path / "missing.png"), audio_path=str(tmp_path / "missing.mp3"), script_text="x")
    assert result["status"] in ("NOT_AVAILABLE",)
    assert "video_path" not in result


@pytest.mark.anyio
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
async def test_avatar_renders_real_mp4(tmp_path):
    import subprocess
    img, wav = tmp_path / "p.png", tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x240", "-frames:v", "1", str(img)],
                   check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", "1", str(wav)],
                   check=True, capture_output=True)
    result = await TalkingAvatarEngine().generate_avatar_video(str(img), str(wav), "x", filename="pytest_avatar.mp4")
    assert result["status"] == "SUCCESS"
