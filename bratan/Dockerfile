FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8

WORKDIR /app

COPY bratan/requirements.txt ./bratan/requirements.txt
RUN pip install --no-cache-dir -r bratan/requirements.txt

COPY bratan ./bratan
RUN mkdir -p /app/bratan/data

CMD ["python", "-m", "bratan"]
