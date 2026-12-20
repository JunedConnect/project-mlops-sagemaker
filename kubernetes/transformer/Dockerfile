FROM python:3.11-slim

WORKDIR /transformer

COPY kubernetes/transformer/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY model/src/data/features.py .
COPY kubernetes/transformer/transformer.py .

USER 1000

ENTRYPOINT ["python", "transformer.py"]
