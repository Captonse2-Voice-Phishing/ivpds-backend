import gc
import subprocess
from pathlib import Path

import pytest

# Imported first: it sets AI_API_KEY before the app reads its settings.
from helpers import API_KEY, SPEECH_TEXT, SPEECH_TEXT_EN, make_settings

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402
from app.language import WhisperLanguageDetector  # noqa: E402
from app.stt import WhisperTranscriber  # noqa: E402


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    # Server exceptions are turned into responses, as they are for a real HTTP client.
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def auth():
    return {"X-API-Key": API_KEY}


def _run(*command: object) -> None:
    subprocess.run([str(part) for part in command], check=True, capture_output=True)


def _ffmpeg(*args: object) -> None:
    _run("ffmpeg", "-nostdin", "-v", "error", "-y", *args)


@pytest.fixture(scope="session")
def samples(tmp_path_factory) -> dict[str, Path]:
    """Real audio files in every supported container, plus files that must be rejected."""
    folder = tmp_path_factory.mktemp("audio")
    files = {name: folder / name for name in [
        "speech.wav", "speech.mp3", "speech.m4a", "speech.ogg", "speech.webm", "speech.flac", "speech.3gp",
        "speech.aac", "speech_en.wav", "tone_stereo_44k.wav", "silence.wav", "video.mp4",
        "text.wav", "empty.wav", "playlist.wav", "concat.wav",
    ]}

    _run("espeak-ng", "-v", "vi", "-s", "140", "-w", files["speech.wav"], SPEECH_TEXT)
    _run("espeak-ng", "-v", "en-us", "-s", "150", "-w", files["speech_en.wav"], SPEECH_TEXT_EN)
    for name, codec in [
        ("speech.mp3", ["-c:a", "libmp3lame"]),
        ("speech.m4a", ["-c:a", "aac"]),
        ("speech.ogg", ["-c:a", "libvorbis"]),
        ("speech.webm", ["-c:a", "libopus"]),
        ("speech.flac", ["-c:a", "flac"]),
        ("speech.3gp", ["-c:a", "aac"]),
        ("speech.aac", ["-c:a", "aac", "-f", "adts"]),
    ]:
        _ffmpeg("-i", files["speech.wav"], *codec, files[name])

    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=5", "-ar", "44100", "-ac", "2",
            files["tone_stereo_44k.wav"])
    _ffmpeg("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "5", files["silence.wav"])
    _ffmpeg("-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10", "-i", files["speech.wav"],
            "-c:v", "mpeg4", "-c:a", "aac", "-shortest", files["video.mp4"])

    files["text.wav"].write_text("this is not audio\n" * 50)
    files["empty.wav"].write_bytes(b"")
    # Playlists disguised as audio: they point FFmpeg at another file on the server.
    files["playlist.wav"].write_text(
        f"#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:0\n#EXTINF:1.0,\nfile://{files['speech.wav']}\n#EXT-X-ENDLIST\n")
    files["concat.wav"].write_text(f"ffconcat version 1.0\nfile {files['speech.wav']}\n")
    return files


@pytest.fixture(scope="session")
def whisper() -> WhisperTranscriber:
    """The real Whisper model, loaded once for the whole test run."""
    settings = make_settings()
    return WhisperTranscriber(
        model=settings.whisper_model,
        compute_type=settings.whisper_compute_type,
        language=settings.whisper_language,
        beam_size=settings.whisper_beam_size,
        cpu_threads=settings.whisper_cpu_threads,
    )


# Module scope, not session: the English models are only used in test_language.py, and keeping them loaded while
# later test modules load PhoWhisper and PhoBERT again runs a Docker VM with 8 GB out of memory.
@pytest.fixture(scope="module")
def english_whisper():
    """The real English Whisper model (AI_WHISPER_MODEL_EN), loaded once per test module."""
    settings = make_settings()
    _skip_unless_mounted(settings.whisper_model_en)
    model = WhisperTranscriber(
        model=settings.whisper_model_en,
        compute_type=settings.whisper_compute_type_en,
        language="en",
        beam_size=settings.whisper_beam_size,
        cpu_threads=settings.whisper_cpu_threads,
    )
    yield model
    del model
    gc.collect()


@pytest.fixture(scope="module")
def language_detector():
    """The real language detection model (AI_LANGUAGE_DETECTOR_MODEL), loaded once per test module."""
    settings = make_settings()
    _skip_unless_mounted(settings.language_detector_model)
    detector = WhisperLanguageDetector(
        model=settings.language_detector_model,
        compute_type=settings.whisper_compute_type,
        cpu_threads=settings.whisper_cpu_threads,
        windows=settings.language_detection_windows,
        window_seconds=settings.language_detection_window_seconds,
        threshold=settings.language_detection_threshold,
    )
    yield detector
    del detector
    gc.collect()


def _skip_unless_mounted(model: str) -> None:
    """The English models are not in the image: they are fetched with tools/stt_models_fetch.py and mounted."""
    if "/" in model and not (Path(model) / "model.bin").is_file():
        pytest.skip(f"{model} is not mounted (run tools/stt_models_fetch.py and mount ai/models/stt)")
