# image being used is python:3.13.18-slim
FROM python@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

WORKDIR /transformer

COPY docker-images/transformer/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY model/src/data/features.py .
COPY docker-images/transformer/transformer.py .

USER 1000

ENTRYPOINT ["python", "transformer.py"]
