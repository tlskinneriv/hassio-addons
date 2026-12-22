#!/usr/bin/with-contenv bashio

export PASSKEY_OVERRIDE=${PASSKEY_OVERRIDE:-$(bashio::config 'passkey_override')}
export LOG_LEVEL=${LOG_LEVEL:-$(bashio::config 'log_level')}
export HA_API_AUTH_TOKEN=${HA_API_AUTH_TOKEN:-$SUPERVISOR_TOKEN}
export HA_API_TIMEOUT=$(bashio::config 'ha_api_timeout' '10')
export HTTP_REQUEST_TIMEOUT=$(bashio::config 'http_request_timeout' '30')
export MAX_THREADS=$(bashio::config 'max_threads' '8')

python3 awnet.py
