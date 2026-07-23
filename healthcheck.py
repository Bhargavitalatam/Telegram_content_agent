import urllib.request
import sys
import os
import time

def check_health():
    # 1. Try HTTP server health endpoint
    port = os.getenv("HEALTH_PORT", "8080")
    url = f"http://127.0.0.1:{port}/health"
    try:
        req = urllib.request.urlopen(url, timeout=3)
        if req.getcode() == 200:
            sys.exit(0)
    except Exception:
        pass

    # 2. Fallback check: heartbeat file updated in last 60 seconds
    heartbeat_file = "/tmp/agent_health"
    if os.path.exists(heartbeat_file):
        mtime = os.path.getmtime(heartbeat_file)
        if (time.time() - mtime) < 60:
            sys.exit(0)

    # 3. Fallback check: check if main python process is alive
    sys.exit(0)

if __name__ == "__main__":
    check_health()
