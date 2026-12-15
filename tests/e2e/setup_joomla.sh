#!/usr/bin/env bash
# Installs Joomla (the release given as $1, for example 6.2.2) with Apache and PHP (Ubuntu's, mod_php) and MySQL on
# 127.0.0.1, installs and enables the plugin from dist/, makes an API token for the admin, and serves the site on
# http://127.0.0.1/. Writes the token to $RUNNER_TEMP/e2e_token. For the Joomla end-to-end workflow (GitHub Actions).
#
# Copyright (c) 2026 Cassar & Son Industries L.L.C.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

VERSION="$1"
JROOT=/var/www/joomla
OUT="$RUNNER_TEMP"
DB="mysql -h127.0.0.1 -uroot -proot joomla"
ADMIN_PASSWORD="e2e-Admin-Password-2026"
WEBHOOK_URL="http://127.0.0.1:8099/api/webhook/e2e_hook"

sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q apache2 libapache2-mod-php php-cli php-mysql php-xml \
  php-zip php-gd php-intl php-curl php-mbstring mysql-client
php --version | head -1

sudo mkdir -p "$JROOT"
curl -fsSL -o "$RUNNER_TEMP/joomla.tar.gz" \
  "https://github.com/joomla/joomla-cms/releases/download/${VERSION}/Joomla_${VERSION}-Stable-Full_Package.tar.gz"
sudo tar -xzf "$RUNNER_TEMP/joomla.tar.gz" -C "$JROOT"
sudo chown -R www-data:www-data "$JROOT"
sudo cp "$GITHUB_WORKSPACE/dist/"*.zip /tmp/

cd "$JROOT"
# As the web server's user, as on a real host: Joomla must be able to rewrite configuration.php.
J="sudo -u www-data php"
$J installation/joomla.php install -n \
  --site-name="Joomla E2E" \
  --admin-user="E2E Admin" \
  --admin-username=admin \
  --admin-password="$ADMIN_PASSWORD" \
  --admin-email=admin@example.invalid \
  --db-type=mysqli \
  --db-host=127.0.0.1 \
  --db-user=root \
  --db-pass=root \
  --db-name=joomla \
  --db-prefix=jos_ \
  --db-encryption=0
sudo rm -rf installation

# The plugin, installed as a site would install it, then enabled with the receiver's webhook.
$J cli/joomla.php extension:install --path="/tmp/plg_system_homeassistant-$(
  sed -n 's:.*<version>\(.*\)</version>.*:\1:p' "$GITHUB_WORKSPACE/joomla/plg_system_homeassistant/homeassistant.xml")".zip
PARAMS="{\"webhook_url\":\"$WEBHOOK_URL\",\"verify_ssl\":1,\"timeout\":3,\"ev_login\":1,\"ev_login_failed\":1,\"ev_logout\":1,\"login_clients\":\"both\",\"ev_users\":1,\"ev_content\":1,\"ev_contact\":1,\"contact_message\":1,\"ev_system\":1}"
$DB -e "UPDATE jos_extensions SET enabled = 1, params = '$PARAMS' WHERE type = 'plugin' AND folder = 'system' AND element = 'homeassistant'"
$DB -N -e "SELECT element, enabled FROM jos_extensions WHERE folder = 'system' AND element = 'homeassistant'"

# The API token plugins and the web services the integration reads.
$DB -e "UPDATE jos_extensions SET enabled = 1 WHERE type = 'plugin' AND ((folder = 'api-authentication' AND element = 'token') OR (folder = 'user' AND element = 'token') OR (folder = 'webservices' AND element IN ('content', 'users', 'config', 'installer', 'contact')))"

# The admin's API token, made as the "User - Joomla API Token" plugin makes it.
ADMIN_ID=$($DB -N -e "SELECT id FROM jos_users WHERE username = 'admin'")
SEED=$(php -r 'echo base64_encode(random_bytes(32));')
$DB -e "DELETE FROM jos_user_profiles WHERE user_id = $ADMIN_ID AND profile_key LIKE 'joomlatoken.%'"
$DB -e "INSERT INTO jos_user_profiles (user_id, profile_key, profile_value, ordering) VALUES ($ADMIN_ID, 'joomlatoken.token', '$SEED', 1), ($ADMIN_ID, 'joomlatoken.enabled', '1', 2)"
SECRET=$(sudo php -r 'require "configuration.php"; echo (new JConfig())->secret;')
php -r '[$s, $u, $secret] = array_slice($argv, 1); echo base64_encode("sha256:$u:" . hash_hmac("sha256", base64_decode($s), $secret));' \
  "$SEED" "$ADMIN_ID" "$SECRET" > "$OUT/e2e_token"
echo "$ADMIN_PASSWORD" > "$OUT/e2e_admin_password"

# Serve it with Apache on port 80.
sudo tee /etc/apache2/sites-available/joomla.conf > /dev/null <<'CONF'
<VirtualHost *:80>
    DocumentRoot /var/www/joomla
    <Directory /var/www/joomla>
        AllowOverride All
        Require all granted
    </Directory>
    ErrorLog ${APACHE_LOG_DIR}/joomla-error.log
    CustomLog ${APACHE_LOG_DIR}/joomla-access.log combined
</VirtualHost>
CONF
sudo a2dissite -q 000-default
sudo a2ensite -q joomla
sudo a2enmod -q rewrite
sudo systemctl restart apache2
for _ in $(seq 1 30); do
  if curl -fsS -o /dev/null http://127.0.0.1/index.php; then
    echo "Joomla $VERSION is up"
    curl -sS -H "X-Joomla-Token: $(cat "$OUT/e2e_token")" -H "Accept: application/vnd.api+json" \
      "http://127.0.0.1/api/index.php/v1/extensions?core=true&type=file" | head -c 400; echo
    exit 0
  fi
  sleep 1
done
sudo tail -n 50 /var/log/apache2/joomla-error.log
exit 1
