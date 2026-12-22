FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

ENV LANG C.UTF-8

# Copy data for add-on
COPY rootfs /
RUN chmod a+x /run.sh
RUN python3 -m pip install requests

CMD [ "/run.sh" ]

LABEL \
    org.opencontainers.image.title: "Home Assistant Add-on: AWNET to HASS" \
    org.opencontainers.image.description: "Addon to capture local Ambient Weather data in Home Assistant" \
    org.opencontainers.image.source: "https://github.com/tlskinneriv/hassio-addons" \
    org.opencontainers.image.licenses: "MIT License"