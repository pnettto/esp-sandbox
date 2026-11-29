# Copy to config.py (git-ignored) and fill in. Never commit config.py.
WIFI_SSID = "your-wifi-name"          # 2.4 GHz only (ESP8266)
WIFI_PASSWORD = "your-wifi-password"

# Local server: your computer's LAN IP and 8090.
# Cloudflare:   "<worker-name>.<your-subdomain>.workers.dev" and 80.
SERVER_HOST = "192.168.1.10"
SERVER_PORT = 8090
TOKEN = "change-me"  # shared secret: python3 -c "import secrets; print(secrets.token_urlsafe(16))"
