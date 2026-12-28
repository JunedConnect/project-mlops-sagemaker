FROM python:3.13-slim AS build

COPY requirements.txt .
RUN pip install --no-cache-dir --target /packages -r requirements.txt


FROM gcr.io/distroless/python3-debian13:nonroot

WORKDIR /app

ENV PYTHONPATH=/packages
COPY --from=build /packages /packages
COPY app.py .
COPY templates templates

EXPOSE 8080

ENTRYPOINT ["python3.13", "-m", "gunicorn", "--bind", "0.0.0.0:8080", "--threads", "4", "--timeout", "60", "app:app"]
