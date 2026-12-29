#!/usr/bin/env python3
"""A stand-in for the 12 GB chat model, for Windows tests: /health, /v1/models (gpt-oss-20b) and chat answers.
Usage: python stub_chat_server.py [port]   (default 8091). It is not a PHD Gatlin process, so upgrades and Quit leave it alone."""
import json, os, sys
from http.server import ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phd_fixtures as F

class Chat(F.Stub):
    def do_GET(self):
        b = json.dumps({"status": "ok", "data": [{"id": "gpt-oss-20b-MXFP4.gguf"}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8091), Chat).serve_forever()
