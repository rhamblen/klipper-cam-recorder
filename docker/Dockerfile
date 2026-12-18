# klipper-cam-recorder: FastAPI web app + ffmpeg recorder.
FROM python:3.13-slim-trixie

# ffmpeg records the camera's MJPEG stream to H.264 (from Phase 1)
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

RUN mkdir -p /config /recordings && chown -R 99:100 /config /recordings

# Stamped by CI so the web page footer shows the commit the image was built from
ARG APP_BUILD=""
ENV APP_BUILD=${APP_BUILD} \
    CR_DATA_DIR=/config \
    CR_RECORDINGS_DIR=/recordings \
    HOME=/tmp \
    PYTHONUNBUFFERED=1

# Unraid's nobody:users so files on shares stay editable
USER 99:100
VOLUME ["/config", "/recordings"]
EXPOSE 8080

HEALTHCHECK --interval=60s --timeout=10s --start-period=20s \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=8)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers"]
