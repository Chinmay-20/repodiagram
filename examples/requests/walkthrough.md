# requests.get() — End-to-End Flow

The `requests` library is a Python HTTP client that wraps the low-level `urllib3` library behind a friendly, human-readable API. This diagram traces a single call to `requests.get(url)` from the public function, through session and request preparation, down to the urllib3 TCP connection, and back up to the caller as a `Response` object.

Open `diagram.drawio` in draw.io (the desktop app or app.diagrams.net). Page 1 is the overview, and each stage below has its own page.

## Stages

1. **Public API Entry**: The user calls requests.get(). This thin wrapper immediately delegates to the lower-level requests.request() function, which creates a temporary Session and calls session.request().
2. **Building the Request**: Session.request() wraps user inputs in a Request object and then calls prepare_request() to produce the wire-ready PreparedRequest — encoding the URL, headers, body, auth, and cookies.
3. **Dispatching via Session.send()**: Session.send() selects the right transport adapter for the URL scheme, times the round trip, fires it via adapter.send(), then extracts cookies from the raw response.
4. **HTTPAdapter Sends over urllib3**: HTTPAdapter.send() resolves the connection pool, verifies TLS certificates, then calls conn.urlopen() on urllib3 — the actual TCP/TLS socket write happens inside urllib3.
5. **Building and Returning Response**: HTTPAdapter.build_response() wraps the urllib3 raw response into a requests Response object. Session.send() then optionally reads and buffers the full body before returning the Response to the caller.

## 1. Public API Entry

The user calls requests.get(). This thin wrapper immediately delegates to the lower-level requests.request() function, which creates a temporary Session and calls session.request().

| Box | What it does | Code |
| --- | --- | --- |
| requests.get() | Public entry point; accepts a URL and optional keyword arguments and forwards them to the internal request() function. | [src/requests/api.py:74](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/api.py#L74) |
| api.request() | Opens a one-shot Session via a context manager, then calls session.request() so the socket is closed automatically when done. | [src/requests/api.py:24](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/api.py#L24) |
| Session created | Initialises default headers, cookies, proxies, verify settings, and mounts the HTTPAdapter for http:// and https://. | [src/requests/sessions.py:442](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/sessions.py#L442) |

Flow:

- requests.get() → api.request(): calls
- api.request() → Session created: creates via `with`

## 2. Building the Request

Session.request() wraps user inputs in a Request object and then calls prepare_request() to produce the wire-ready PreparedRequest — encoding the URL, headers, body, auth, and cookies.

| Box | What it does | Code |
| --- | --- | --- |
| Session.request() | Accepts all HTTP parameters, constructs a Request, prepares it into a PreparedRequest, merges environment settings, then calls send(). | [src/requests/sessions.py:557](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/sessions.py#L557) |
| Request object | A simple data-holder for method, URL, headers, body, auth, cookies, and hooks before any encoding is applied. | [src/requests/models.py:284](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/models.py#L284) |
| Session.prepare_request() | Merges per-request values with session-level defaults for headers, cookies, and auth, then calls PreparedRequest.prepare(). | [src/requests/sessions.py:511](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/sessions.py#L511) |
| PreparedRequest.prepare() | Encodes the URL, normalises the HTTP method, serialises the body, sets auth headers, and attaches cookies ready to send over the wire. | [src/requests/models.py:424](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/models.py#L424) |
| merge_environment_settings() | Checks REQUESTS_CA_BUNDLE and CURL_CA_BUNDLE environment variables and merges proxy, verify, stream, and cert settings. | [src/requests/sessions.py:831](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/sessions.py#L831) |

Flow:

- Session.request() → Request object: creates
- Session.request() → Session.prepare_request(): calls
- Session.prepare_request() → PreparedRequest.prepare(): calls prepare()
- Session.request() → merge_environment_settings(): calls

## 3. Dispatching via Session.send()

Session.send() selects the right transport adapter for the URL scheme, times the round trip, fires it via adapter.send(), then extracts cookies from the raw response.

| Box | What it does | Code |
| --- | --- | --- |
| Session.send() | Resolves proxies, picks the adapter, records start time, calls adapter.send(), then handles redirect chains and cookies. | [src/requests/sessions.py:752](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/sessions.py#L752) |
| Session.get_adapter() | Walks the ordered prefix map (e.g. 'https://', 'http://') and returns the first matching HTTPAdapter. | [src/requests/sessions.py:870](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/sessions.py#L870) |
| dispatch_hook() | Calls every callable registered under the 'response' hook key, allowing user code to inspect or modify the response. | [src/requests/hooks.py:32](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/hooks.py#L32) |
| extract_cookies_to_jar() | Reads Set-Cookie headers from the raw urllib3 response and stores them in the session's persistent cookie jar. | [src/requests/sessions.py:799](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/sessions.py#L799) |

Flow:

- Session.send() → Session.get_adapter(): calls
- Session.send() → dispatch_hook(): fires after response
- Session.send() → extract_cookies_to_jar(): persists cookies

## 4. HTTPAdapter Sends over urllib3

HTTPAdapter.send() resolves the connection pool, verifies TLS certificates, then calls conn.urlopen() on urllib3 — the actual TCP/TLS socket write happens inside urllib3.

| Box | What it does | Code |
| --- | --- | --- |
| HTTPAdapter.send() | Obtains a connection pool, verifies the cert path, resolves the URL, sets timeouts, calls urlopen, and maps urllib3 exceptions to requests exceptions. | [src/requests/adapters.py:634](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L634) |
| get_connection_with_tls_context() | Builds TLS/SSL parameters and retrieves the correct urllib3 HTTPConnectionPool from the PoolManager for the target host. | [src/requests/adapters.py:455](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L455) |
| cert_verify() | Sets cert_reqs, ca_certs, cert_file, and key_file on the connection object according to the verify and cert arguments. | [src/requests/adapters.py:307](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L307) |
| urllib3 PoolManager | urllib3's connection-pool manager that reuses TCP connections across requests to the same host. | [src/requests/adapters.py:262](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L262) |
| conn.urlopen() | urllib3 opens (or reuses) a socket, performs TLS handshake if needed, writes the HTTP request bytes, and returns a raw response object. | [src/requests/adapters.py:696](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L696) |

Flow:

- HTTPAdapter.send() → get_connection_with_tls_context(): resolves pool
- get_connection_with_tls_context() → urllib3 PoolManager: calls connection_from_host
- HTTPAdapter.send() → cert_verify(): verifies TLS cert
- HTTPAdapter.send() → conn.urlopen(): sends bytes
- conn.urlopen() → HTTPAdapter.send(): returns raw response

## 5. Building and Returning Response

HTTPAdapter.build_response() wraps the urllib3 raw response into a requests Response object. Session.send() then optionally reads and buffers the full body before returning the Response to the caller.

| Box | What it does | Code |
| --- | --- | --- |
| HTTPAdapter.build_response() | Creates a Response, sets status_code, headers, encoding, url, cookies, and stores the urllib3 response as response.raw. | [src/requests/adapters.py:365](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L365) |
| Response object | The object returned to the caller, holding status_code, headers, cookies, elapsed time, and the raw response body stream. | [src/requests/models.py:732](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/models.py#L732) |
| Response.content | If stream=False (the default), iterates over the urllib3 body chunks and buffers them all into bytes before returning. | [src/requests/models.py:1035](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/models.py#L1035) |

Flow:

- HTTPAdapter.build_response() → Response object: populates and returns
- Response object → Response.content: eagerly reads body
- Response.content → Response object: stored in _content
