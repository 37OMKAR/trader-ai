"""
Market AI — Voice & Avatar Briefing REST Endpoints
Serves live neural TTS audio files and talking avatar briefing videos.
"""

from typing import Optional
from pathlib import Path
from pydantic import BaseModel
from apps.api.app.core.security import require_api_key
from fastapi import Depends, APIRouter, HTTPException
from fastapi.responses import FileResponse
from services.voice_engine.tts_engine import KokoroTTSEngine
from services.voice_engine.avatar_engine import TalkingAvatarEngine

router = APIRouter(prefix="/voice", tags=["Voice & Avatar Engine"])

tts_engine = KokoroTTSEngine()
avatar_engine = TalkingAvatarEngine()


class BriefingAudioRequest(BaseModel):
    text: str
    voice: Optional[str] = "en_in_male"


class AvatarVideoRequest(BaseModel):
    image_path: Optional[str] = "assets/presenter.png"
    script_text: Optional[str] = None
    text: Optional[str] = None  # web client sends `text`


@router.post("/synthesize-briefing", dependencies=[Depends(require_api_key)])
async def synthesize_briefing(req: BriefingAudioRequest):
    return await tts_engine.synthesize_briefing_audio(req.text)


@router.post("/generate-avatar", dependencies=[Depends(require_api_key)])
async def generate_avatar(req: AvatarVideoRequest):
    script = (req.script_text or req.text or "").strip()
    if not script:
        raise HTTPException(status_code=422, detail="script_text (or text) is required")
    audio_res = await tts_engine.synthesize_briefing_audio(script)
    if audio_res.get("status") != "SUCCESS":
        raise HTTPException(status_code=503, detail="No TTS engine available — run: pip install edge-tts")
    return await avatar_engine.generate_avatar_video(
        image_path=req.image_path or "assets/presenter.png",
        audio_path=audio_res["file_path"],
        script_text=script,
    )


@router.get("/stream/{filename}")
async def stream_audio(filename: str):
    """Streams generated MP3/WAV briefing audio file."""
    file_path = Path("artifacts/audio") / Path(filename).name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Audio file not found.")
    return FileResponse(file_path, media_type="audio/mpeg")


@router.get("/avatar-stream/{filename}")
async def stream_avatar_video(filename: str):
    """Streams rendered avatar video file."""
    file_path = Path("artifacts/avatar_videos") / Path(filename).name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Avatar video file not found.")
    return FileResponse(file_path, media_type="video/mp4")
