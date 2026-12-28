# image being used is python:3.13.18-slim
FROM python@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build

COPY requirements.txt .
RUN pip install --no-cache-dir --target /packages -r requirements.txt


# image being used is gcr.io/distroless/python3-debian13:nonroot
FROM gcr.io/distroless/python3-debian13@sha256:ea9e345788506e3b546f48ac256f461ab4c98bd08360878ae27fb1ec500304f0

WORKDIR /app

ENV PYTHONPATH=/packages
COPY --from=build /packages /packages
COPY app.py .
COPY templates templates

EXPOSE 8080

ENTRYPOINT ["python3.13", "-m", "gunicorn", "--bind", "0.0.0.0:8080", "--threads", "4", "--timeout", "60", "app:app"]
