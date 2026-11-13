#!/bin/bash
# Generate self-signed SAML SP certificate for development

set -e

CERT_DIR="saml/certs"
mkdir -p "$CERT_DIR"

CERT_FILE="$CERT_DIR/sp.crt"
KEY_FILE="$CERT_DIR/sp.key"

if [ -f "$CERT_FILE" ] && [ -f "$KEY_FILE" ]; then
    echo "✓ SP certificate already exists: $CERT_FILE"
    echo "✓ SP key already exists: $KEY_FILE"
    exit 0
fi

echo "Generating self-signed SAML SP certificate..."

openssl req -x509 -nodes -days 3650 \
    -newkey rsa:2048 \
    -keyout "$KEY_FILE" \
    -out "$CERT_FILE" \
    -subj "/CN=dart-bms-sp/O=Dartmouth College/C=US"

echo "✓ Generated: $CERT_FILE"
echo "✓ Generated: $KEY_FILE"
echo ""
echo "SP Certificate:"
openssl x509 -in "$CERT_FILE" -text -noout | head -20
