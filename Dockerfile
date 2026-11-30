# Runs the same app locally: docker build -t hydrosense . && docker run -p 8501:8501 hydrosense
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# LightGBM (on-demand scenarios) needs the OpenMP runtime, which the slim image lacks.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY streamlit_app.py ./
COPY .streamlit ./.streamlit
COPY hydrosense ./hydrosense
COPY config ./config
COPY artefacts ./artefacts
COPY data/manifest.json ./data/manifest.json
# static/ holds the deploy's build.json, which is not in git; locally the app shows "dev".
RUN mkdir -p static

RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health')"
CMD ["python", "-m", "streamlit", "run", "streamlit_app.py", "--server.port=8501", "--server.address=0.0.0.0"]
