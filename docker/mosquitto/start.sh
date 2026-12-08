#!/bin/sh
set -eu

dir=/tmp/mosquitto
rm -rf "$dir"
mkdir -p "$dir"
mosquitto_passwd -b -c "$dir/passwd" iot-agent "$MQTT_IOTA_PASSWORD"
mosquitto_passwd -b "$dir/passwd" devices "$MQTT_DEVICES_PASSWORD"
cp /mosquitto/config/acl "$dir/acl"
chown -R mosquitto:mosquitto "$dir"
chmod 600 "$dir/passwd" "$dir/acl"

exec /docker-entrypoint.sh /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf
