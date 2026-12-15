#!/usr/bin/env bash
# Installs Joomla (the release given as $1, for example 6.2.2) in $JROOT with MySQL on 127.0.0.1, installs and
# enables the plugin from dist/, makes an API token for the admin, and serves the site on 127.0.0.1:8080.
# Writes the token to $JROOT/../e2e_token. For the Joomla end-to-end workflow (GitHub Actions, Ubuntu).
#
# Copyright (c) 2026 Cassar & Son Industries L.L.C. All Rights Reserved.
set -euo pipefail

VERSION="$1"
JROOT="${JROOT:-$RUNNER_TEMP/joomla}"
DB="mysql -h127.0.0.1 -uroot -proot joomla"
ADMIN_PASSWORD="e2e-Admin-Password-2026"
WEBHOOK_URL="http://127.0.0.1:8099/api/webhook/e2e_hook"

mkdir -p "$JROOT"
curl -fsSL -o "$RUNNER_TEMP/joomla.tar.gz" \
  "https://github.com/joomla/joomla-cms/releases/download/${VERSION}/Joomla_${VERSION}-Stable-Full_Package.tar.gz"
tar -xzf "$RUNNER_TEMP/joomla.tar.gz" -C "$JROOT"

cd "$JROOT"
php installation/joomla.php install -n \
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
rm -rf installation

# The plugin, installed as a site would install it, then enabled with the receiver's webhook.
php cli/joomla.php extension:install --path="$GITHUB_WORKSPACE/dist/plg_system_homeassistant-$(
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
SECRET=$(php -r 'require "configuration.php"; echo (new JConfig())->secret;')
php -r '[$s, $u, $secret] = array_slice($argv, 1); echo base64_encode("sha256:$u:" . hash_hmac("sha256", base64_decode($s), $secret));' \
  "$SEED" "$ADMIN_ID" "$SECRET" > "$JROOT/../e2e_token"
echo "$ADMIN_PASSWORD" > "$JROOT/../e2e_admin_password"

# Serve it (PHP's own server: one request at a time, which the test allows for).
nohup php -S 127.0.0.1:8080 -t "$JROOT" > "$JROOT/../php-server.log" 2>&1 &
for _ in $(seq 1 30); do
  if curl -fsS -o /dev/null http://127.0.0.1:8080/index.php; then
    echo "Joomla $VERSION is up"
    exit 0
  fi
  sleep 1
done
cat "$JROOT/../php-server.log"
exit 1
