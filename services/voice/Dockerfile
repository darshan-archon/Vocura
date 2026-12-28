FROM python:3.12-slim
WORKDIR /app
COPY runtime.constraints .
COPY requirements.txt ./
RUN pip install --no-cache-dir -c runtime.constraints -r requirements.txt
COPY requirements-indic.txt .
RUN pip install --no-cache-dir -c runtime.constraints -r requirements-indic.txt
COPY worker.py background.py pauses.py cloud_speech.py media_trace.py decode_ahead.py acoustics.py room_roles.py outcome.py providers.py sarvam_keys.py sarvam_rest.py spare_voice.py free_speech.py speaker_split.py overlap_audio.py hinglish.py local_speech.py prepare_models.py phone_lifecycle.py phone.py check_speech.py check_keys.py check_local_speech.py check_journey.py check_phone.py check_interruption.py check_local_room.py check_hindi_routes.py check_acoustics.py ./
COPY engine ./engine
COPY lines ./lines
RUN python worker.py download-files
CMD ["python","worker.py","start"]
