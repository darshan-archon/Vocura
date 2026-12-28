"""Saaras REST for short, mono 16 kHz PCM turns. No redirects or retries."""
import http.client
import io
import json
import secrets
import wave

HOST = "api.sarvam.ai"
SETTINGS = {"model": "saaras:v4", "mode": "codemix", "language_code": "hi-IN"}


def valid_key(key):
    """Reject shell placeholders and invalid headers without guessing provider key formats."""
    return (isinstance(key, str) and bool(key) and key.isascii() and key.isprintable()
            and not any(c.isspace() or c in "$%{}\"'" for c in key))


class Transcript(str):
    """Retain the language hint on this result only, without changing the text API."""
    def __new__(cls,text,language):
        result=super().__new__(cls,text)
        result.language_hint=language
        return result


class Rejected(RuntimeError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"Sarvam HTTP {status}")


def transcribe(key, pcm, *, timeout=35, language_code="hi-IN", conn=None):
    """`conn` is a connection the caller has already opened; it is closed here. Without one, a new one is opened."""
    if not valid_key(key):
        raise ValueError("Invalid or unresolved Sarvam credential. Use the resolved free speech setting.")
    if language_code not in ("hi-IN", "unknown"):
        raise ValueError("Unsupported speech language")
    settings = {**SETTINGS, "language_code": language_code}
    wav = io.BytesIO()
    with wave.open(wav, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        out.writeframes(pcm)
    boundary = secrets.token_hex(20)
    fields = "".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
                     for name, value in settings.items())
    file = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="clip.wav"\r\n'
            'Content-Type: audio/wav\r\n\r\n')
    body = (fields + file).encode() + wav.getvalue() + f"\r\n--{boundary}--\r\n".encode()
    conn = conn or http.client.HTTPSConnection(HOST, timeout=timeout)
    try:
        conn.request("POST", "/speech-to-text", body, {
            "api-subscription-key": key,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        })
        response = conn.getresponse()
        if response.status != 200:
            raise Rejected(response.status)
        data=json.loads(response.read(256 * 1024))
        transcript=data["transcript"]
        if not isinstance(transcript, str):
            raise ValueError("Invalid transcript")
        detected=data.get("language_code")
        if language_code=="unknown" and isinstance(detected,str):
            return Transcript(transcript,detected.lower().split("-")[0])
        return transcript
    finally:
        conn.close()
