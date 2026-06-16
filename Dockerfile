FROM mcr.microsoft.com/playwright/python:v1.60.0-jammy

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install chromium

COPY src/ src/
COPY utils/ utils/

RUN mkdir -p data

EXPOSE 12000

# gunicorn: 生产 WSGI；workers=1 避免多进程共写 sqlite checkpoint
CMD ["gunicorn", \
     "-w", "1", \
     "-t", "300", \
     "-b", "0.0.0.0:12000", \
     "src.main:app"]
