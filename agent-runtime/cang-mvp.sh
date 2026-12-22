set -eu
cd /opt/jarvis-agents/nginx
docker exec material-platform-nginx cat /etc/nginx/conf.d/jarvis.conf > before-cang.conf
cmp before-cang.conf jarvis.conf
cat > /etc/systemd/system/cang-forward.socket <<'UNIT'
[Unit]
[Socket]
ListenStream=172.19.0.1:18766
FreeBind=yes
[Install]
WantedBy=sockets.target
UNIT
cat > /etc/systemd/system/cang-forward.service <<'UNIT'
[Unit]
Requires=cang-review.service
After=cang-review.service
[Service]
User=jarvis-store
ExecStart=/usr/lib/systemd/systemd-socket-proxyd /run/cang-review/http.sock
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
UNIT
systemctl daemon-reload
systemctl enable --now cang-forward.socket
python3 - <<'PY'
from pathlib import Path
s=Path('before-cang.conf').read_text()
assert '/cang/' not in s
Path('jarvis.conf').write_text(s.replace(' location = /jarvis {',''' location = /cang { return 301 /cang/; }
 location ^~ /cang/ {
  proxy_pass http://172.19.0.1:18766/;
  proxy_set_header Host 127.0.0.1:8766;
  add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
  client_max_body_size 16k;
 }
 location = /jarvis {'''))
PY
docker exec material-platform-nginx wget -qO /dev/null --header='Host: 127.0.0.1:8766' http://172.19.0.1:18766/docs
docker cp jarvis.conf material-platform-nginx:/etc/nginx/conf.d/jarvis.conf
docker exec material-platform-nginx nginx -t
docker exec material-platform-nginx nginx -s reload
