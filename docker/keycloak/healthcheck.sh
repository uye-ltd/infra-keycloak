#!/usr/bin/env bash
# The base image has no curl. Ask the management port for readiness, which includes the database.
set -euo pipefail

exec 3<> /dev/tcp/127.0.0.1/9000
printf 'GET /health/ready HTTP/1.0\r\nHost: localhost\r\n\r\n' >&3
read -r -t 4 _ status _ <&3
[ "$status" = 200 ]
