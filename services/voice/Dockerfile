FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "livekit-agents[sarvam,silero]==1.9.1" httpx
COPY worker.py outcome.py phone.py check_speech.py check_journey.py check_phone.py ./
RUN python worker.py download-files
CMD ["python","worker.py","start"]
