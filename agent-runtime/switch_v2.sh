set -eu
cd /root/jarvis-pilot
umask 077
base=/opt/jarvis-agents
drop=/etc/systemd/system/jarvis-api.service.d
test ! -e "$drop/cang-v2.conf"
mkdir pre-v2
cp "$base/api.py" "$base/worker.py" pre-v2/
cat > pre-v2/rollback.sh <<'BACK'
set -eu
cd /root/jarvis-pilot
systemctl stop jarvis-agent@material jarvis-agent@content jarvis-api
cp pre-v2/{api,worker}.py /opt/jarvis-agents/
if test -e /etc/systemd/system/jarvis-api.service.d/cang-v2.conf; then
 mv /etc/systemd/system/jarvis-api.service.d/cang-v2.conf pre-v2/
fi
systemctl daemon-reload
systemctl start jarvis-api jarvis-agent@material jarvis-agent@content
BACK
trap 'bash pre-v2/rollback.sh' ERR
systemctl stop jarvis-api
python3 - <<'PY'
import sqlite3
assert not sqlite3.connect('file:/var/lib/jarvis-agents/queue.db?mode=ro',uri=True).execute("select 1 from jobs where status in ('pending','running')").fetchone()
PY
systemctl stop jarvis-agent@material jarvis-agent@content
ml/bin/python migrate_v2.py cutover
chown jarvis-store:jarvis-store /var/lib/cang-v2/藏经阁v2.sqlite*
install -m 644 api.py worker.py cang.py bridge.py "$base/"
install -d -m 755 "$drop"
cat > "$drop/cang-v2.conf" <<'UNIT'
[Unit]
After=
After=network.target
[Service]
User=jarvis-store
Group=jarvis-agent
WorkingDirectory=/var/lib/cang-v2
Environment=HOME=/var/lib/cang-v2
RuntimeDirectory=cang-v2
RuntimeDirectoryMode=0750
ReadWritePaths=
ReadWritePaths=/var/lib/cang-v2 /run/cang-v2
UNIT
systemctl daemon-reload
systemctl start jarvis-api
curl --retry 6 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:8765/health
runuser -u jarvis-agent -- /opt/jarvis-agents/venv/bin/python -c "import sys;sys.path.insert(0,'/opt/jarvis-agents');import bridge;assert bridge.call('material','recover')"
python3 - <<'PY'
import urllib.request as u,json,sqlite3
def req(path,data=None):
 return json.load(u.urlopen('http://127.0.0.1:8765/'+path,json.dumps(data).encode() if data else None))
c=sqlite3.connect('file:queue-pre-v2.sqlite?mode=ro',uri=True)
assert {r[0] for r in c.execute('select id from assets')}=={x['id'] for x in req('assets')['items']}
assert len(req('jobs')['items'])==c.execute('select count(*) from jobs').fetchone()[0]
assert len(req('recommend',{'text':'胃癌治疗'})['items'])<=2
PY
systemctl start jarvis-agent@material jarvis-agent@content
trap - ERR
