FROM python:3.13-slim AS build
RUN pip install --no-cache-dir uv==0.11.*
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY jaagte ./jaagte
RUN uv sync --locked --no-dev --no-editable

FROM python:3.13-slim
RUN useradd --system --no-create-home watchman
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER watchman
EXPOSE 8000
CMD ["uvicorn", "--factory", "jaagte.api:create_app", "--host", "0.0.0.0", "--port", "8000"]
