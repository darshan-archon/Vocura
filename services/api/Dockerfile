FROM python:3.12-slim
WORKDIR /app
COPY runtime.constraints .
COPY requirements.txt .
RUN pip install --no-cache-dir -c runtime.constraints -r requirements.txt
COPY . .
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000"]
