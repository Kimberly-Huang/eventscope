#!/bin/sh
# Substitute ${API_URL} in config.js at container startup.
# Runs before nginx starts (placed in /docker-entrypoint.d/).
set -e
envsubst '${API_URL}' \
  < /usr/share/nginx/html/config.js.template \
  > /usr/share/nginx/html/config.js
echo "config.js: API_URL=${API_URL}"
