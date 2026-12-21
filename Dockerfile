FROM python:3.12-slim
WORKDIR /app
COPY src ./src
COPY demo.py ./
COPY data ./data
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1
CMD ["python3", "demo.py"]
