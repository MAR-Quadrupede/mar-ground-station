FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    linux-headers-generic \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8765 8000

ENV GS_HOST=0.0.0.0
ENV GS_WS_PORT=8765
ENV GS_HTTP_PORT=8000
ENV LORA_BACKEND=auto

CMD ["python", "-m", "groundstation.main"]
