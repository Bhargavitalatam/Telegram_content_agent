import os
import sys
import time
import asyncio
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

from src.config import config
from src.db import db
from src.bot import build_application

class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/health':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(b'{"status": "healthy"}')
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass # Suppress HTTP server logging output

def run_health_server():
    port = config.HEALTH_PORT
    server = HTTPServer(('0.0.0.0', port), HealthCheckHandler)
    print(f"Health check HTTP server listening on port {port}")
    server.serve_forever()

def update_heartbeat():
    """Touch heartbeat file for fallback health checks."""
    while True:
        try:
            with open("/tmp/agent_health", "w") as f:
                f.write(str(time.time()))
        except Exception:
            pass
        time.sleep(10)

def main():
    print("Starting Telegram Content Agent...")
    
    # 1. Initialize SQLite Database
    db.init_db()
    print("Database initialized successfully.")

    # 2. Start Health Check HTTP server in background thread
    health_thread = threading.Thread(target=run_health_server, daemon=True)
    health_thread.start()

    # 3. Start Heartbeat updater thread
    heartbeat_thread = threading.Thread(target=update_heartbeat, daemon=True)
    heartbeat_thread.start()

    # 4. Build and start Telegram Bot using Long Polling
    app = build_application()

    if config.TELEGRAM_BOT_TOKEN and not config.TELEGRAM_BOT_TOKEN.startswith("123456789") and config.TELEGRAM_BOT_TOKEN != "MOCK_TOKEN_FOR_TESTING":
        print("Bot is starting long polling loop...")
        app.run_polling()
    else:
        print("TELEGRAM_BOT_TOKEN is not set or using mock token. Agent service running in standby mode.")
        print("Healthcheck endpoints remain active and healthy.")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            print("Shutting down agent.")

if __name__ == "__main__":
    main()
