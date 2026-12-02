FROM nginx:stable-alpine

COPY --chmod=644 nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=644 index.html styles.css app.js config.js sw.js manifest.webmanifest /usr/share/nginx/html/
COPY --chmod=644 icons/app-192.png icons/app-512.png /usr/share/nginx/html/icons/
RUN chmod 755 /usr/share/nginx/html/icons

EXPOSE 80
