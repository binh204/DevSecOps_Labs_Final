#!/bin/bash

echo ""
echo "========== OWASP ZAP =========="

ZAP_TARGET="${ZAP_TARGET:-http://192.168.11.129:3001}"
echo "Target: $ZAP_TARGET"

mkdir -p ./reports/zap

docker compose run --pull missing --rm \
    -e PYTHONUNBUFFERED=1 \
    zap \
    zap-full-scan.py \
    -t "$ZAP_TARGET" \
    -j \
    -m 3 \
    -T 10 \
    -I \
    -d \
    -z "-config connection.timeoutInSecs=5" \
    -r report.html \
    -J report.json \
    -w report.md \
    -x report.xml

exit_code=$?

chmod -R 777 ./reports/zap 2>/dev/null || true

echo ""
echo "========== ZAP RESULT =========="
echo "ZAP Exit Code: $exit_code"

if [ $exit_code -eq 3 ]; then
    echo "OWASP ZAP execution failed!" >&2
    exit 1
fi

WorkspaceReport="./reports/zap"
Destination="/home/soc_server/reports/zap"

if [[ "$Destination" =~ ^[A-Za-z]:/ ]] && [[ "$OSTYPE" != "msys" && "$OSTYPE" != "cygwin" ]]; then
    echo "Windows destination path detected on Linux. Skipping copy."
else
    mkdir -p "$Destination"
    cp -r "$WorkspaceReport"/* "$Destination/"
    echo "Reports copied successfully."
fi

echo ""
echo "Destination: $Destination"
echo ""
echo "OWASP ZAP completed."