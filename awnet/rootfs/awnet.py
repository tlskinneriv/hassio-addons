# Adapted for use in Home Assistant by Dan C Williams, tlskinneriv  # noqa: D100, INP001

# https://austinsnerdythings.com/2021/03/20/handling-data-from-ambient-weather-ws-2902c-to-mqtt/?unapproved=64&moderation-hash=2c93b4c769f98120c9adae6be6ca2f18#comment-64
# Python script to decode Ambient Weather data (from WS-2902C and similar)
# and publish to MQTT.
# original author: Austin of austinsnerdythings.com
# publish date: 2021-03-20

# In the event this script is to be used outside of this container configuration, the
# following environment variables must be set for proper operation:
#
# HA_API_BASE_URL: The base URL to your HA instance's API; e.g.
# http://homeassistant.local:8123/api/
# HA_API_AUTH_TOKEN: A long-lived access token for HA. Create one under user
# profile -> security.
#
# Optional variables:
#
# HTTP_LISTEN_HOST: Default: "" (all IP addresses); the host that this script will
# listen on for updates from the AWNET device
# HTTP_LISTEN_PORT: Default: 7080; The port that this script should listen on for
# updates from the AWNET device
# HA_API_VALIDATE_CERTIFICATE: Default: True; if set to True, verifies the SSL
# certificate on HTTPS requests
# LOG_LEVEL: Default: WARNING; log level setting; one of: DEBUG, INFO, WARNING, ERROR,
# CRITICAL
# HA_API_TIMEOUT: Default: 10; seconds to wait for Home Assistant to accept an update
# before giving up on it
# HTTP_REQUEST_TIMEOUT: Default: 30; seconds to wait on a connection from the AWNET
# device before dropping it
# MAX_THREADS: Default: 8; most device requests handled at once; extra connections are
# dropped until a slot frees up
# PASSKEY_OVERRIDE: Default: ""; In the event that the PASSKEY value for the device is
# not a MAC address, use this field to statically set it to your devices MAC address.

import json
import logging
import os
import re
import sys
import threading
from http import HTTPStatus
from socketserver import ThreadingMixIn
from typing import Any, override
from urllib.parse import parse_qs, urljoin
from wsgiref.headers import Headers
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

import requests

# Constants
ATTR_PASSKEY = "PASSKEY"
CONF_MAC = "station_mac"
CONF_NAME = "station_name"
MAX_REQUEST_LINE_LENGTH = 65536
MAX_QUERYSTRING_READ_AHEAD = 3

_LOGGER = logging.getLogger(__name__)

# Set global vars
PASSKEY_OVERRIDE = os.environ.get("PASSKEY_OVERRIDE", "")
LOG_LEVEL = os.getenv("LOG_LEVEL", "WARNING")
HTTP_LISTEN_HOST = os.getenv("HTTP_LISTEN_HOST", "")
HTTP_LISTEN_PORT = int(os.getenv("HTTP_LISTEN_PORT", "7080"))
HA_API_AUTH_TOKEN = os.getenv("HA_API_AUTH_TOKEN", "test")
HA_API_BASE_URL = os.getenv("HA_API_BASE_URL", "http://supervisor/core/api/")
HA_API_VALIDATE_CERTIFICATE = (
    os.getenv("HA_API_VALIDATE_CERTIFICATE", "True").lower() == "true"
)
HA_API_TIMEOUT = float(os.getenv("HA_API_TIMEOUT", "10"))
HTTP_REQUEST_TIMEOUT = float(os.getenv("HTTP_REQUEST_TIMEOUT", "30"))
MAX_THREADS = max(1, int(os.getenv("MAX_THREADS", "8")))
SUPERVISOR_TOKEN = os.getenv("SUPERVISOR_TOKEN")


# format_mac from homeassistant.helpers.device_registry
# ruff: disable[PLR2004, ERA001]
def format_mac(mac: str) -> str:
    """Format the mac address string for entry into dev reg."""
    to_test = mac

    if len(to_test) == 17 and to_test.count(":") == 5:
        return to_test.lower()

    if len(to_test) == 17 and to_test.count("-") == 5:
        to_test = to_test.replace("-", "")
    elif len(to_test) == 14 and to_test.count(".") == 2:
        to_test = to_test.replace(".", "")

    if len(to_test) == 12:
        # no : included
        return ":".join(to_test.lower()[i : i + 2] for i in range(0, 12, 2))

    # Not sure how formatted, return original
    return mac


# ruff: enable[PLR2004, ERA001]


def get_headers(environ: dict) -> dict[str, Any]:
    """Get the headers from the environment, Content-Type is the special one."""
    headers = Headers([])
    for header, value in environ.items():
        if header.startswith("HTTP_"):
            headers[header[5:].replace("_", "-")] = value
    if "CONTENT_TYPE" in environ:
        headers["CONTENT-TYPE"] = environ["CONTENT_TYPE"]
    return headers


def send_discovery(passkey: str) -> None:
    """Send a discovery notification to HA Supervisor."""
    if not SUPERVISOR_TOKEN:
        _LOGGER.info("Supervisor token is not set; not sending discovery")
        return

    head = {
        "Authorization": "Bearer " + SUPERVISOR_TOKEN,
        "content-type": "application/json",
    }
    good_responses = [200, 201]

    url = urljoin("http://supervisor", "discovery")

    passkey_formatted = format_mac(passkey)

    payload = {
        "service": "awnet_local",
        "config": {
            CONF_MAC: passkey_formatted,
            CONF_NAME: f"Weather Station {passkey_formatted}",
        },
    }

    payload_json = json.dumps(payload)

    try:
        response = requests.post(
            url,
            data=payload_json,
            headers=head,
            verify=HA_API_VALIDATE_CERTIFICATE,
            timeout=HA_API_TIMEOUT,
        )
    except requests.exceptions.RequestException:
        _LOGGER.exception("Failed to send data to HA Supervisor")
        return

    _LOGGER.info(
        "Payload: %s to %s with headers %s; %s",
        payload_json,
        url,
        head,
        response.content,
    )
    if response.status_code not in good_responses:
        _LOGGER.error(
            "Failed to send data to HA Supervisor. HTTP error code: %s.",
            response.status_code,
        )


def publish(payload: dict[str, Any], *, return_response: bool = True) -> None:
    """Publishes data to the Ambient Weather Station - Local service."""
    payload_json = json.dumps(payload)

    head = {
        "Authorization": "Bearer " + HA_API_AUTH_TOKEN,
        "content-type": "application/json",
    }
    good_responses = [200, 201]

    return_query = "?return_response" if return_response else ""
    url = urljoin(HA_API_BASE_URL, f"services/awnet_local/update{return_query}")

    # Without a timeout, a single stalled request to Home Assistant blocks this process
    # forever and every later update from the device is lost until the add-on is
    # restarted.
    try:
        response = requests.post(
            url,
            data=payload_json,
            headers=head,
            verify=HA_API_VALIDATE_CERTIFICATE,
            timeout=HA_API_TIMEOUT,
        )
    except requests.exceptions.RequestException:
        _LOGGER.exception("Failed to send data to Home Assistant")
        _LOGGER.warning(
            "Home Assistant may not be available to receive requests. This update was "
            "dropped."
        )
        return

    _LOGGER.info(
        "Payload: %s to %s with headers %s; %s",
        payload_json,
        url,
        head,
        response.content,
    )

    # Check for older version of awnet_local that doesn't support returning a response
    if response.status_code == HTTPStatus.BAD_REQUEST:
        try:
            data = response.json()
            if (
                isinstance(data, dict)
                and "message" in data
                and "Remove return_response" in data["message"]
            ):
                _LOGGER.warning(
                    "Service not expecting return_response, retrying without. To "
                    "suppress this warning, update to Ambient Weather Station - Local "
                    "(awnet_local) v1.4.0 or greater."
                )
                publish(payload=payload, return_response=False)
                return
        except requests.exceptions.JSONDecodeError:
            _LOGGER.warning(
                "Response content from service call is not valid JSON: %s",
                response.content,
            )

    # If running in HA Supervisor, check output of service call to see if discovery is
    # needed.
    if SUPERVISOR_TOKEN:
        try:
            data = response.json()
            if (
                isinstance(data, dict)
                and "service_response" in data
                and data["service_response"].get("discovery_needed", False)
            ):
                send_discovery(data["service_response"]["discovery_mac"])
        except requests.exceptions.JSONDecodeError:
            _LOGGER.warning(
                "Response content from service call is not valid JSON: %s",
                response.content,
            )

    if response.status_code not in good_responses:
        _LOGGER.error(
            "Failed to send data to Home Assistant. HTTP error code: %s.",
            response.status_code,
        )
        if response.status_code == HTTPStatus.BAD_REQUEST:
            _LOGGER.warning(
                "'Ambient Weather Station - Local' may not be set up. Please install it"
                " from HACS/Marketplace and set it up with your device's MAC address."
            )
            _LOGGER.info(
                "Sending discovery request for MAC/PASSKEY: %s", payload[ATTR_PASSKEY]
            )
            send_discovery(payload[ATTR_PASSKEY])
        elif response.status_code == HTTPStatus.BAD_GATEWAY:
            _LOGGER.warning("Home Assistant may not be available to receive requests.")
        else:
            _LOGGER.warning("An unknown error occurred.")


def handle_results(result: dict[str, Any]) -> None:
    """
    Handle the dictionary-like result from parsing the request from the station.

    Variable `result` is a dictionary-like object. List of variables include:
        stationtype: ['AMBWeatherV4.2.9'], PASSKEY: ['<station_mac_address>'],
        dateutc: ['2021-03-20 17:12:27'], tempinf: ['71.1'], humidityin: ['36'],
        baromrelin: ['29.693'], baromabsin: ['24.549'],    tempf: ['58.8'],
        battout: ['1'], humidity: ['32'], winddir: ['215'],windspeedmph: ['0.0'],
        windgustmph: ['0.0'], maxdailygust: ['3.4'], hourlyrainin: ['0.000'],
        eventrainin: ['0.000'], dailyrainin: ['0.000'], weeklyrainin: ['0.000'],
        monthlyrainin: ['0.000'], totalrainin: ['0.000'], solarradiation: ['121.36'],
        uv: ['1'], batt_co2: ['1']
    """
    # This changes the resulting key values from lists to single values
    for key, value in result.items():
        if len(value) == 1:
            result[key] = value[0]
        else:
            _LOGGER.error("Unexpected list size for key %s", key)
    m = re.search(
        pattern=r"(?:[a-f0-9]{2}[\.\-:]?){5}[a-f0-9]{2}",
        string=PASSKEY_OVERRIDE,
        flags=re.IGNORECASE,
    )
    if m is not None:
        _LOGGER.debug("%s override: %s", ATTR_PASSKEY, m[0])
        result[ATTR_PASSKEY] = m[0]
    publish(result)


def application(environ: dict[str, Any], start_response: callable) -> list:
    """Processes the HTTP request from the station."""
    # the FQDN (i.e. /data?stationtype=AMBWeatherV4.2.9&&tempinf=71.1&humidityin=35)
    # adapted the code to reflect comment from original blog post.
    _LOGGER.debug("Environ is: %s", environ)
    headers = get_headers(environ)
    _LOGGER.debug("Headers: \n\n%s", headers)
    result = parse_qs(environ["QUERY_STRING"])
    _LOGGER.debug("Full Data: %s", result)
    # send to our other function to deal with the results.
    # result is a dict
    if len(result) == 0:
        start_response("400 Bad Request", [("Content-Type", "text/plain")])
        response_body = "Missing query string"
        _LOGGER.debug("Bad Request: %s", response_body)
        _LOGGER.error(
            "Query string could not be detected in the request. Is the query string"
            "character '?' in the path?"
        )
    else:
        handle_results(result)
        # we need to return a response. HTTP code 200 means everything is OK. other HTTP
        # codes include 404 not found and such.
        start_response("200 OK", [("Content-Type", "text/plain")])
        # the response doesn't actually need to contain anything
        response_body = ""
        _LOGGER.debug("Valid Request")
    # return the encoded bytes of the response_body.
    # for python 2 (don't use python 2), the results don't need to be encoded
    return [response_body.encode()]


class AWNETWSGIRequestHandler(WSGIRequestHandler):
    """WSGI handler for requests from the station."""

    # Applied to each connection socket; stops a half-open or stalled connection from
    # holding a worker forever.
    timeout = HTTP_REQUEST_TIMEOUT

    @override
    def handle(self) -> None:
        """Handles the request including a timeout in case the station is slow."""
        try:
            super().handle()
        except TimeoutError:
            _LOGGER.warning(
                "Timed out waiting for the device to finish its request from %s",
                self.client_address[0],
            )

    @override
    def parse_request(self) -> bool:
        """
        Parses the raw request from the station.

        Adds in logic to handle the poorly formed (non-compliant) request strings that
        some Ambient Weather devices send.
        """
        requestline = str(self.raw_requestline, "iso-8859-1")
        requestline = requestline.rstrip("\r\n")
        _LOGGER.debug("original requestline: %s", requestline)
        extra_lines_read = 0
        while (
            re.search(
                pattern=r"\s+HTTP/\d+\.\d+$", string=requestline, flags=re.IGNORECASE
            )
            is None
        ):
            if extra_lines_read == MAX_QUERYSTRING_READ_AHEAD:
                _LOGGER.warning(
                    "%s extra lines read to detect querystring, but still not detected"
                    " properly. Aborting extra line reads.",
                    MAX_QUERYSTRING_READ_AHEAD,
                )
                break
            raw_extraline = self.rfile.readline(MAX_REQUEST_LINE_LENGTH + 1)
            if len(raw_extraline) > MAX_REQUEST_LINE_LENGTH:
                self.requestline = ""
                self.request_version = ""
                self.command = ""
                self.send_error(HTTPStatus.URI_TOO_LONG)
                return False
            extraline = str(raw_extraline, "iso-8859-1")
            extraline = extraline.rstrip("\r\n")
            _LOGGER.debug("extraline: %s", extraline)
            requestline += extraline
            extra_lines_read += 1
        if extra_lines_read > 0:
            new_raw_requestline = requestline.encode("iso-8859-1")
            if len(new_raw_requestline) > MAX_REQUEST_LINE_LENGTH:
                self.requestline = ""
                self.request_version = ""
                self.command = ""
                self.send_error(HTTPStatus.URI_TOO_LONG)
                return False
            self.raw_requestline = new_raw_requestline
            _LOGGER.debug("new raw_requestline: %s", self.raw_requestline)
        return super().parse_request()

    @override
    def log_message(self, format: str, *args: tuple[Any]) -> None:
        """Send log messages to logger instead of stderr."""
        _LOGGER.info(format, *args)


# ruff: disable[ANN001, ANN002, ANN201, ANN204, ANN003]
class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    """
    Handle WSGI requests in a threaded manner.

    Handles each device request in its own thread so one slow request cannot block the
    others. At most MAX_THREADS requests are handled at once, so a flood of connections
    cannot exhaust the add-on; connections beyond the limit are closed immediately
    instead of queuing a thread.
    """

    daemon_threads = True

    @override
    def __init__(self, *args, **kwargs):
        self._request_slots = threading.BoundedSemaphore(MAX_THREADS)
        super().__init__(*args, **kwargs)

    @override
    def process_request(self, request, client_address):
        """Ensure there is a request slot available before processing."""
        if not self._request_slots.acquire(blocking=False):
            _LOGGER.warning(
                "All %s request threads are busy; dropping connection from %s",
                MAX_THREADS,
                client_address[0],
            )
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            # The thread never started, so give its slot back.
            self._request_slots.release()
            raise

    @override
    def process_request_thread(self, request, client_address):
        """Process the request in the thread, then release the request slot."""
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._request_slots.release()


# ruff: enable[ANN001, ANN002, ANN201, ANN204, ANN003]

if __name__ == "__main__":
    from wsgiref.simple_server import make_server

    logging.basicConfig(
        stream=sys.stdout,
        format="[%(asctime)s] [%(levelname)-8s] %(message)s (%(filename)s:%(lineno)d)",
        level=LOG_LEVEL,
    )

    # log variable values for DEBUG
    _LOGGER.info("LOG_LEVEL: %s", LOG_LEVEL)
    _LOGGER.info("HTTP_LISTEN_HOST: %s", HTTP_LISTEN_HOST)
    _LOGGER.info("HTTP_LISTEN_PORT: %s", HTTP_LISTEN_PORT)
    _LOGGER.info("HA_API_AUTH_TOKEN: %s", HA_API_AUTH_TOKEN)
    _LOGGER.info("HA_API_BASE_URL: %s", HA_API_BASE_URL)
    _LOGGER.info("HA_API_VALIDATE_CERTIFICATE: %s", HA_API_VALIDATE_CERTIFICATE)
    _LOGGER.info("HA_API_TIMEOUT: %s", HA_API_TIMEOUT)
    _LOGGER.info("HTTP_REQUEST_TIMEOUT: %s", HTTP_REQUEST_TIMEOUT)
    _LOGGER.info("MAX_THREADS: %s", MAX_THREADS)
    _LOGGER.info("SUPERVISOR_TOKEN: %s", SUPERVISOR_TOKEN)

    httpd = make_server(
        HTTP_LISTEN_HOST,
        HTTP_LISTEN_PORT,
        application,
        server_class=ThreadingWSGIServer,
        handler_class=AWNETWSGIRequestHandler,
    )
    _LOGGER.info("Serving on http://%s:%s", HTTP_LISTEN_HOST, HTTP_LISTEN_PORT)

    httpd.serve_forever()
