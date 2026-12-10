FROM python:3.11-slim
WORKDIR /app
COPY src ./src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 QUARRY_DB=/state/quarry.sqlite
EXPOSE 8080
CMD ["python3", "-m", "quarry", "serve", "--host", "0.0.0.0"]
