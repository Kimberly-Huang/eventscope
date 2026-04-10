FROM nginx:1.27-alpine

# Copy static assets
COPY index.html style.css app.js /usr/share/nginx/html/

# config.js is a template — envsubst replaces ${API_URL} at startup
COPY config.js /usr/share/nginx/html/config.js.template

# nginx:alpine processes *.template files in /etc/nginx/templates/ at startup via envsubst
COPY nginx.template.conf /etc/nginx/templates/default.conf.template

# Entrypoint: substitute ${API_URL} in config.js, then start nginx
COPY docker-entrypoint.sh /docker-entrypoint.d/40-substitute-config.sh
RUN chmod +x /docker-entrypoint.d/40-substitute-config.sh

# Railway injects $PORT; default to 80 for local Docker usage
ENV PORT=80
ENV API_URL=http://localhost:8000

EXPOSE 80
