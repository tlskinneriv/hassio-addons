#!/usr/bin/env bash

AWNET_URL="${AWNET_URL:-http://127.0.0.1:7080}"

DATE=$(date +"%Y-%m-%d+%H:%M:%S")

echo "testing standard MAC as passkey"
curl "${AWNET_URL}/?PASSKEY=DE:AD:BE:EF:FA:CE&tempf=75&dateutc=${DATE}"

echo "testing realworld 1"
curl "${AWNET_URL}/?stationtype=AMBWeatherV4.3.2&PASSKEY=80:71:30:7D:51:86&dateutc=${DATE}&tempinf=68.7&humidityin=30&baromrelin=28.984&baromabsin=28.984&tempf=18.0&humidity=74&winddir=299&windspeedmph=4.5&windgustmph=5.8&maxdailygust=20.6&hourlyrainin=0.000&eventrainin=0.000&dailyrainin=0.000&weeklyrainin=0.000&monthlyrainin=0.024&yearlyrainin=0.024&solarradiation=127.10&uv=1&temp2f=36.1&temp3f=36.7&humidity3=53&temp4f=59.2&humidity4=40&temp5f=66.6&humidity5=35&temp6f=66.4&humidity6=37&temp7f=67.6&humidity7=34&batt_co2=1"