FROM python:3.11-slim

WORKDIR /app

# Install Python requirements
RUN pip install --no-cache-dir fastapi uvicorn google-adk google-cloud-aiplatform python-dotenv jinja2

# Copy application files
COPY pyproject.toml README.md main.py ./
COPY templates ./templates/

# Expose port
EXPOSE 8000

ENV PORT=8000

# Run uvicorn using shell form to expand $PORT
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
