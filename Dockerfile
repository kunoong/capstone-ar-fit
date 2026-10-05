# 시연용 배포 (#34) — 판정 API 와 웹 화면을 한 컨테이너로. Render 가 PORT 를 정해 준다
FROM python:3.11-slim

WORKDIR /app
RUN pip install --no-cache-dir "shapely>=2.1" "fastapi>=0.110" "uvicorn[standard]>=0.29" "usd-core>=24.0"

# 패키지로 설치하지 않고 src 를 그대로 쓴다 — api.py 가 저장소 위치를 기준으로 web/, examples/ 를 찾기 때문
COPY src ./src
COPY web ./web
COPY examples ./examples
COPY extraction/products ./extraction/products

ENV PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    ARFIT_DB=/tmp/products.db

EXPOSE 8000
CMD ["sh", "-c", "uvicorn arfit.api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
