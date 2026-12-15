#!/usr/bin/env bash
# One-time install on an Ubuntu/Debian VPS (run as root from the unzipped applyover folder).
set -euo pipefail
APP=/opt/applyover
apt-get update -y && apt-get install -y python3 python3-venv python3-pip nginx certbot python3-certbot-nginx
id applyover >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin applyover
mkdir -p $APP && cp -r . $APP && chown -R applyover:applyover $APP
sudo -u applyover python3 -m venv $APP/.venv
sudo -u applyover $APP/.venv/bin/pip install -r $APP/requirements.txt
if [ ! -f $APP/.env ]; then
  cp $APP/.env.example $APP/.env
  sudo -u applyover $APP/.venv/bin/python $APP/cli.py gen-keys >> $APP/.env
  chown applyover:applyover $APP/.env && chmod 600 $APP/.env
fi
cp $APP/deploy/applyover.service /etc/systemd/system/
cp $APP/deploy/nginx.conf /etc/nginx/sites-available/applyover
ln -sf /etc/nginx/sites-available/applyover /etc/nginx/sites-enabled/applyover
systemctl daemon-reload && systemctl enable --now applyover && nginx -t && systemctl reload nginx
sudo -u applyover crontab $APP/deploy/crontab.txt
echo
echo "Done. Next:"
echo "  1. nano $APP/.env      (set BASE_URL, LLM_API_KEY, SMTP_*; generated keys were added at the bottom)"
echo "  2. certbot --nginx -d <your-domain>"
echo "  3. cd $APP && sudo -u applyover .venv/bin/python cli.py create-admin you@yourdomain"
echo "  4. systemctl restart applyover"
