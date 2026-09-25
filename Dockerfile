FROM python:3.12-slim AS build
WORKDIR /app
# uv-removed:0.6 /uv /usr/local/bin/uv
COPY pyproject.toml README.md ./
COPY src ./src
RUN uv export --locked --no-dev --no-emit-project -o requirements.txt \
    && pip install --no-cache-dir --prefix=/install -r requirements.txt \
    && pip install --no-cache-dir --no-deps --prefix=/install .

FROM python:3.12-slim
RUN useradd --create-home --uid 10001 hoofline \
    && mkdir -p /data && chown hoofline:hoofline /data
COPY --from=build /install /usr/local
USER hoofline
WORKDIR /data
ENV HOOFLINE_DB=/data/yard.db \
    HOOFLINE_LOG_LEVEL=INFO \
    PYTHONUNBUFFERED=1
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD ["hoofline", "healthcheck"]
ENTRYPOINT ["hoofline"]
CMD ["health"]
