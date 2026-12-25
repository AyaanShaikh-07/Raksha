"""Keep the test suite offline: no Gnani, Groq, OpenStreetMap or MongoDB calls, whatever .env contains."""

import os
import socket

os.environ["RAKSHA_LIVE_SPEECH"] = "0"
os.environ["RAKSHA_MONGODB_URI"] = " "
os.environ["RAKSHA_LLM_URL"] = " "
os.environ["RAKSHA_LLM_API_KEY"] = " "
for _name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ.pop(_name, None)

_LOCAL = {"localhost", "127.0.0.1", "::1", None, ""}
_real_getaddrinfo = socket.getaddrinfo


def _offline_getaddrinfo(host, *args, **kwargs):
    if host in _LOCAL:
        return _real_getaddrinfo(host, *args, **kwargs)
    raise socket.gaierror(f"network is disabled in tests: {host}")


# The browser tests in tests/e2e start their own server and opt out with RAKSHA_E2E=1.
if os.environ.get("RAKSHA_E2E") != "1":
    socket.getaddrinfo = _offline_getaddrinfo
