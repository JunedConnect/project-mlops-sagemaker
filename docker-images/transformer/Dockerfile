FROM python:3.13-slim

WORKDIR /transformer

COPY docker-images/transformer/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY model/src/data/features.py .
COPY docker-images/transformer/transformer.py .

USER 1000

ENTRYPOINT ["python", "transformer.py"]
