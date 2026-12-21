FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 VIDEOMD_CONTAINER=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/videomd
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY videomd/ videomd/
EXPOSE 5001
CMD ["python", "-m", "videomd", "studio", "/work/movie.video.md"]
