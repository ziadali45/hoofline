FROM python:3.12-slim AS build
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install . \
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
