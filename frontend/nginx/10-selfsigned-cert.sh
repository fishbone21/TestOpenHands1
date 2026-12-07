#!/bin/sh
# 인증서가 없으면 자체 서명 인증서를 만든다(사내망 전용 설치용).
# Let's Encrypt를 쓰면 SSL_CERT/SSL_KEY 가 /etc/letsencrypt 경로를 가리키므로 이 스크립트는 건너뛴다.
set -e
if [ ! -f "$SSL_CERT" ] || [ ! -f "$SSL_KEY" ]; then
  case "$SSL_CERT" in
    /etc/nginx/certs/*)
      echo "[insacard] 자체 서명 인증서 생성: ${SERVER_NAME}"
      mkdir -p /etc/nginx/certs
      openssl req -x509 -nodes -newkey rsa:2048 -days 825 \
        -keyout "$SSL_KEY" -out "$SSL_CERT" \
        -subj "/CN=${SERVER_NAME}" \
        -addext "subjectAltName=DNS:${SERVER_NAME},DNS:localhost,IP:127.0.0.1" >/dev/null 2>&1
      ;;
    *)
      echo "[insacard] 인증서 파일이 없습니다: $SSL_CERT (install.txt의 HTTPS 설정 참고)" >&2
      exit 1
      ;;
  esac
fi
