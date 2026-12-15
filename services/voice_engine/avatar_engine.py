"""
Market AI — Talking Avatar Video Engine.
Renders a real MP4: the presenter portrait with a slow push-in, muxed with the
briefing audio, using ffmpeg. If ffmpeg or the portrait is missing it says so
instead of writing a fake file.
"""

import asyncio
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from packages.market_calendar.calendar import IST_TIMEZONE


class TalkingAvatarEngine:
    def __init__(self):
        self.output_dir = Path("artifacts/avatar_videos")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    async def generate_avatar_video(self, image_path: str, audio_path: str, script_text: str,
                                    filename: Optional[str] = None) -> Dict[str, Any]:
        filename = filename or f"avatar_briefing_{datetime.now(IST_TIMEZONE).strftime('%Y%m%d_%H%M%S')}.mp4"
        out_path = self.output_dir / filename
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            return {"status": "NOT_AVAILABLE", "reason": "ffmpeg is not installed or not on PATH."}
        if not Path(image_path).exists():
            return {"status": "NOT_AVAILABLE", "reason": f"Presenter image not found: {image_path}"}
        if not audio_path or not Path(audio_path).exists():
            return {"status": "NOT_AVAILABLE", "reason": "Briefing audio was not generated."}
        cmd = [
            ffmpeg, "-y", "-loop", "1", "-i", image_path, "-i", audio_path,
            "-vf", "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,"
                   "zoompan=z='min(zoom+0.0006,1.12)':d=1:s=1280x720:fps=25,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-c:a", "aac", "-b:a", "128k",
            "-shortest", str(out_path),
        ]
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL,
                                                    stderr=asyncio.subprocess.PIPE)
        _, err = await proc.communicate()
        if proc.returncode != 0 or not out_path.exists():
            return {"status": "FAILED", "reason": err.decode(errors="ignore")[-400:]}
        return {
            "status": "SUCCESS",
            "video_path": str(out_path),
            "filename": filename,
            "source_image": image_path,
            "source_audio": audio_path,
            "script_length_chars": len(script_text),
            "generated_at": datetime.now(IST_TIMEZONE).isoformat(),
        }
