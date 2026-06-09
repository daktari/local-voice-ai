#!/usr/bin/env python3
"""
Simple FastAPI server for Whisper STT using faster-whisper.
OpenAI-compatible API endpoint.
"""

import os
import tempfile
import logging
from pathlib import Path
from typing import Optional

import ssl
ssl._create_default_https_context = ssl._create_unverified_context

# Disable SSL verification for requests
try:
    import requests
    from requests import adapters
    from urllib3.util.ssl_ import create_urllib3_context
    import urllib3
    urllib3.disable_warnings()

    class SSLAdapter(adapters.HTTPAdapter):
        def init_poolmanager(self, *args, **kwargs):
            context = create_urllib3_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            kwargs['ssl_context'] = context
            return super().init_poolmanager(*args, **kwargs)

    original_session = requests.Session
    def patched_session():
        session = original_session()
        session.mount('https://', SSLAdapter())
        session.verify = False
        return session
    requests.Session = patched_session
    requests.sessions.Session = patched_session
except Exception as e:
    logging.warning(f"Failed to patch requests SSL: {e}")

from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.responses import JSONResponse
import uvicorn

# Disable HF transfer acceleration (causes SSL issues)
os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "0")

# Uninstall hf-xet if present (Rust backend doesn't respect SSL settings)
try:
    import subprocess
    subprocess.run(["pip", "uninstall", "-y", "hf-xet"], capture_output=True)
except:
    pass

from faster_whisper import WhisperModel

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s:%(name)s:%(message)s"
)
logger = logging.getLogger("whisper-server")

# Global model instance
whisper_model: Optional[WhisperModel] = None

MODEL_NAME = os.environ.get("MODEL_NAME", "Systran/faster-whisper-small")
DEVICE = os.environ.get("DEVICE", "cpu")
COMPUTE_TYPE = os.environ.get("COMPUTE_TYPE", "int8")

app = FastAPI(title="Whisper STT Server")


def load_model():
    """Load the Whisper model."""
    global whisper_model
    logger.info(f"Loading Whisper model: {MODEL_NAME} on {DEVICE} with {COMPUTE_TYPE}")

    try:
        # Try loading from cached path first - check both possible locations
        cache_paths = [
            "/data",  # Docker volume mount
            "/root/.cache/huggingface"  # Default HF cache
        ]

        local_model_path = None
        for cache_path in cache_paths:
            test_path = f"{cache_path}/models--Systran--faster-whisper-small/snapshots/536b0662742c02347bc0e980a01041f333bce120"
            if os.path.exists(test_path):
                local_model_path = test_path
                logger.info(f"Found model at: {local_model_path}")
                break

        if local_model_path:
            logger.info(f"Loading model from local cache: {local_model_path}")
            whisper_model = WhisperModel(
                local_model_path,
                device=DEVICE,
                compute_type=COMPUTE_TYPE,
                local_files_only=True
            )
        else:
            logger.info(f"Local model not found, downloading from {MODEL_NAME}")
            whisper_model = WhisperModel(
                MODEL_NAME,
                device=DEVICE,
                compute_type=COMPUTE_TYPE,
                download_root="/data"
            )

        logger.info("Model loaded successfully")
    except Exception as e:
        logger.error(f"Failed to load model: {e}")
        raise


@app.on_event("startup")
async def startup_event():
    """Load model on startup."""
    load_model()


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {
        "status": "ok",
        "model_loaded": whisper_model is not None,
        "model_name": MODEL_NAME
    }


@app.post("/v1/audio/transcriptions")
async def transcribe(
    file: UploadFile = File(...),
    model: str = Form(default="whisper"),
    language: Optional[str] = Form(default=None),
    prompt: Optional[str] = Form(default=None),
    response_format: str = Form(default="json"),
    temperature: float = Form(default=0.0)
):
    """
    OpenAI-compatible transcription endpoint.
    """
    if whisper_model is None:
        raise HTTPException(status_code=503, detail="Model not loaded")

    # Save uploaded file to temporary location
    with tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename).suffix) as tmp_file:
        content = await file.read()
        tmp_file.write(content)
        tmp_path = tmp_file.name

    try:
        # Transcribe
        logger.info(f"Transcribing file: {file.filename}")
        segments, info = whisper_model.transcribe(
            tmp_path,
            language=language,
            initial_prompt=prompt,
            temperature=temperature,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500)
        )

        # Collect all segments
        text_segments = []
        for segment in segments:
            text_segments.append(segment.text)

        full_text = " ".join(text_segments).strip()

        logger.info(f"Transcription: {full_text[:100]}...")

        # Return OpenAI-compatible response
        return JSONResponse({
            "text": full_text
        })

    except Exception as e:
        logger.error(f"Transcription error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        # Clean up temp file
        try:
            os.unlink(tmp_path)
        except:
            pass


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=80,
        log_level="info"
    )
