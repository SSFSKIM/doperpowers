"""sminos_http — the request handler of the bridge's two small servers (sminos_bridge, sminos_holder): what they use
of http.server's BaseHTTPRequestHandler, and nothing more.

A bridge child runs for every session, and http.server is some 4 MB of it: it loads http.client, and with it the
email package, ssl and the rest, to read a few header lines. The interface is http.server's (`command`, `path`,
`headers.get`, `get_all`, `rfile`, `wfile`, `connection`, send_response, send_header, end_headers, a `do_<METHOD>` a method), so
is the wire: the status line and the Server and Date headers, and 100 Continue to a client that waits for one. One
request a connection, as both servers always answered (`Connection: close`), so `close_connection` is nobody's to
read. A malformed request is answered as http.server answers it, with JSON for its HTML page; a malformed header
line, which http.server passes over, is refused.
`tests/test_light_bridge.py` holds the two to each other."""

import json
import socketserver
import sys
import time

LINE = 65536
HEADERS = 100
REASONS = {100: "Continue", 200: "OK", 202: "Accepted", 204: "No Content", 400: "Bad Request", 403: "Forbidden",
           404: "Not Found", 409: "Conflict", 410: "Gone", 413: "Request Entity Too Large",
           414: "Request-URI Too Long", 422: "Unprocessable Entity", 423: "Locked", 425: "Too Early",
           429: "Too Many Requests", 431: "Request Header Fields Too Large", 500: "Internal Server Error",
           501: "Not Implemented", 502: "Bad Gateway", 503: "Service Unavailable", 504: "Gateway Timeout",
           505: "HTTP Version Not Supported"}
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class Headers:
    """A request's header fields, looked up without regard to case: the first of a name repeated, or all."""

    def __init__(self):
        self.fields = {}

    def get(self, name, default=None):
        return self.fields.get(name.lower(), [default])[0]

    def get_all(self, name, default=None):
        return self.fields.get(name.lower(), default)


class Bad(Exception):
    """A request refused before its method ran: (status, reason)."""


class Handler(socketserver.StreamRequestHandler):
    server_version = "sminos"

    def handle(self):
        self.out = []
        self.command = ""
        self.headers = Headers()
        line = self.rfile.readline(LINE + 1)
        if not line:
            return
        try:
            if len(line) > LINE:
                raise Bad(414, REASONS[414])
            self.requestline = str(line, "iso-8859-1").rstrip("\r\n")
            self.parse_request()
            method = getattr(self, "do_" + self.command, None)
            if method is None:
                raise Bad(501, "Unsupported method (%r)" % self.command)
        except Bad as e:
            status, reason = e.args
            data = json.dumps({"error": reason}).encode()
            self.send_response(status, reason)
            self.send_header("Connection", "close")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
            return
        method()
        self.wfile.flush()

    def parse_request(self):
        """The request line and the header fields read into `command`, `path` and `headers`: True, else Bad is raised."""
        line = self.requestline
        words = line.split()
        if len(words) != 3:
            raise Bad(400, "Bad request syntax (%r)" % line)
        self.command, path, version = words
        if version not in ("HTTP/1.1", "HTTP/1.0"):
            self.command = ""
            raise Bad(505 if version.startswith("HTTP/2") else 400, "Bad request version (%r)" % version)
        self.path = "/" + path.lstrip("/") if path.startswith("//") else path
        for _ in range(HEADERS + 1):
            raw = self.rfile.readline(LINE + 1)
            if len(raw) > LINE:
                raise Bad(431, "Line too long")
            if raw in (b"\r\n", b"\n", b""):
                break
            text = str(raw, "iso-8859-1").rstrip("\r\n")
            name, colon, value = text.partition(":")
            if not colon or name != name.strip():   # a folded field too, which HTTP/1.1 retired
                raise Bad(400, "Bad header line (%r)" % text[:200])
            self.headers.fields.setdefault(name.lower(), []).append(value.lstrip(" \t"))
        else:
            raise Bad(431, "Too many headers")
        if version == "HTTP/1.1" and self.headers.get("Expect", "").lower() == "100-continue":
            self.wfile.write(b"HTTP/1.1 100 Continue\r\n\r\n")
        return True

    def send_response(self, status, reason=None):
        t = time.gmtime()
        self.out += ["HTTP/1.1 %d %s" % (status, REASONS.get(status, "") if reason is None else reason),
                     "Server: %s Python/%s" % (self.server_version, sys.version.split()[0]),
                     "Date: %s, %02d %s %d %02d:%02d:%02d GMT" % (DAYS[t.tm_wday], t.tm_mday, MONTHS[t.tm_mon - 1],
                                                                 t.tm_year, t.tm_hour, t.tm_min, t.tm_sec)]

    def send_header(self, name, value):
        self.out.append("%s: %s" % (name, value))

    def end_headers(self):
        out, self.out = self.out, []
        self.wfile.write(("\r\n".join(out) + "\r\n\r\n").encode("latin-1", "strict"))
