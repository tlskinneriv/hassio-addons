# Changelog

All notable changes to this project will be documented in this file.

## [1.2.0] - 2026-12-23

### Added

- Support for discovery via HA Supervisor, with lite-touch config for "Ambient Weather Station - Local" (awnet_local)
  v1.4.0 or greater. For instances where the `awnet.py` script is used outside of the HA container, this feature is not
  available.
- Test suite (pytest) for `awnet.py`.

### Fixed

- Receiver could stop processing updates permanently while still showing as running, until the add-on was restarted. A
  single request to Home Assistant that never completed, or a device connection left open without sending, blocked the
  single-threaded server forever. Requests to Home Assistant now time out (`HA_API_TIMEOUT`, default 10 s), idle device
  connections time out (`HTTP_REQUEST_TIMEOUT`, default 30 s), and each device request is handled in its own thread,
  with at most `MAX_THREADS` (default 8) handled at once so a flood of connections cannot crash the add-on. Addresses
  [#18](https://github.com/tlskinneriv/hassio-addons/issues/18). Thanks @ziptbm!

### Changed

- HOUSEKEEPING: Remove unsupported build architectures, update base container to
  ghcr.io/home-assistant/base-python:3.14-alpine3.24
- Adjust run script to set environment vars without considering previous values. Only set PASSKEY_OVERRIDE if it exists
  in the config.
- Formatting and refactoring for ruff
- HOUSEKEEPING: Adjust Dockerfile to suppress build warnings.

## [1.1.3] - 2025-01-09

### Fixed

- Fixed typo in run script for PASSKEY_OVERRIDE. Closes [#19](https://github.com/tlskinneriv/hassio-addons/issues/19).
- HOUSEKEEPING: Updated base container to python:3.13-alpine3.21.

## [1.1.2] - 2024-07-20

### Added

- Meaningful log messages for when HA is unavailable or the Ambient Weather Station - Local integration is not set up.

### Changed

- HOUSEKEEPING: Updated base container to python3.12/alpine3.20.

### Fixed

- Update script to enable usage outside of HA OS. Closes [#15](https://github.com/tlskinneriv/hassio-addons/issues/15).
- Allow capital characters in MAC address override.

## [1.1.1] - 2024-03-30

### Changed

- Update logging format to include file name and line number for easier troubleshooting; update format for readability.
- Update logger for WSGI to use the built-in Python logger (and not log out to stderr, thanks @jruby411!).

## [1.1.0] - 2024-01-27

### Changed

- Add MAC address override option to add-on. Add the MAC address of the device in the option to
  override the PASSKEY data.

## [1.0.1] - 2023-09-09

### Changed

- Update the way that malformed requests are handled: instead of assuming that the data will be
  parsed into the headers, look for the broken request string and reassemble it. Limit to 3 lines of
  lookahead to prevent server blocking if the request is highly malformed.
- HOUSEKEEPING: Updated base container to python3.11/alpine3.18.
- HOUSEKEEPING: Updated devcontainer config to be compliant with current VS Code recommendations.

## [1.0.0] - 2023-03-02

### Added

- Add support for building all architectures

### Changed

- Change path of awnet files

### Housekeeping

- Update devcontainer to use root, add extensions
- GitHub actions
- config.json and repository.json -> yaml

## [0.1.2] - 2022-08-03

### Added

- More debug logs
- Helpful error message if query string is missing
- Log level option to the configuration, default is WARNING

### Fixed

- Updated handling of the request to return 400 on requests with no query string
- Updated handling of the request to support the malformed HTTP request from WS-5000 devices. Closes #7.

## [0.1.1] - 2022-05-22

- Add `"init": false` to `config.json` to resolve issues with the s6 overlay issue. Closes #5.
- Updates the documentation to be more clear about add-on setup and configuration of the Ambient Weather device.

## [0.1.0] - 2022-01-01

- Initial release of this project
