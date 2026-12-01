FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[ai]"

# Mount your spec at /spec/openapi.yaml, or pass another path/URL as the command.
EXPOSE 8000
ENTRYPOINT ["api-mock-ai"]
CMD ["serve", "/spec/openapi.yaml", "--host", "0.0.0.0", "--port", "8000"]
