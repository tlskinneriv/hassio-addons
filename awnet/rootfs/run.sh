#!/command/with-contenv bashio
# shellcheck shell=bash

if bashio::config.exists 'passkey_override'; then
    PASSKEY_OVERRIDE=$(bashio::config 'passkey_override')
    export PASSKEY_OVERRIDE
fi
LOG_LEVEL=$(bashio::config 'log_level' 'WARNING')
HA_API_AUTH_TOKEN=$SUPERVISOR_TOKEN
HA_API_TIMEOUT=$(bashio::config 'ha_api_timeout' '10')
HTTP_REQUEST_TIMEOUT=$(bashio::config 'http_request_timeout' '30')
MAX_THREADS=$(bashio::config 'max_threads' '8')

export LOG_LEVEL HA_API_AUTH_TOKEN HA_API_TIMEOUT HTTP_REQUEST_TIMEOUT MAX_THREADS

python3 awnet.py
