FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY data ./data
ENV RAW_PBF=/srv/data/area.osm.pbf \
    FIXED_PBF=/work/fixed.osm.pbf \
    ISSUES_JSON=/work/issues.json
# The API runs as an ordinary user. prep (docker-compose.yml) stays root: it writes the shared work volume,
# which older setups created as root.
RUN useradd --no-create-home --uid 10001 app
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
