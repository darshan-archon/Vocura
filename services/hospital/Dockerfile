FROM python:3.12-slim
WORKDIR /app
COPY runtime.constraints .
COPY requirements.txt .
RUN pip install --no-cache-dir -c runtime.constraints -r requirements.txt
COPY . .
# Nothing here writes to its own files, so a break-in should not be able to either.
USER 10001:10001
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8100","--no-access-log"]
