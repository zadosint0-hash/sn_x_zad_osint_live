FROM python:3.12-slim
RUN apt-get update && apt-get install -y ffmpeg
WORKDIR /app
COPY . .
RUN pip install -r requirements.txt
CMD gunicorn -w 1 --threads 8 --timeout 600 -b 0.0.0.0:${PORT:-10000} wsgi:app
