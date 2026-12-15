<?php

/**
 * System - Home Assistant: sends the site's events to a Home Assistant webhook (the Joomla integration's).
 *
 * The events are queued while the page runs and sent once it is done (a shutdown function, so a redirect after a
 * sign-in or a save does not lose them; under PHP-FPM the visitor's page is finished first). Sending never stops the
 * site: an unreachable Home Assistant only writes a line to the homeassistant.php log.
 *
 * Copyright (c) 2026 Cassar & Son Industries L.L.C.
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

namespace CassarSon\Plugin\System\HomeAssistant\Extension;

use Joomla\CMS\Event\Application\AfterSaveConfigurationEvent;
use Joomla\CMS\Event\Contact\SubmitContactEvent;
use Joomla\CMS\Event\Extension\AfterInstallEvent;
use Joomla\CMS\Event\Extension\AfterUninstallEvent;
use Joomla\CMS\Event\Extension\AfterUpdateEvent;
use Joomla\CMS\Event\Model\AfterChangeStateEvent;
use Joomla\CMS\Event\Model\AfterDeleteEvent;
use Joomla\CMS\Event\Model\AfterSaveEvent;
use Joomla\CMS\Event\User\AfterDeleteEvent as UserAfterDeleteEvent;
use Joomla\CMS\Event\User\AfterLoginEvent;
use Joomla\CMS\Event\User\AfterSaveEvent as UserAfterSaveEvent;
use Joomla\CMS\Event\User\LoginFailureEvent;
use Joomla\CMS\Event\User\LogoutEvent;
use Joomla\CMS\Log\Log;
use Joomla\CMS\Plugin\CMSPlugin;
use Joomla\CMS\Uri\Uri;
use Joomla\Database\DatabaseAwareInterface;
use Joomla\Database\DatabaseAwareTrait;
use Joomla\Database\ParameterType;
use Joomla\Event\Event;
use Joomla\Event\SubscriberInterface;
use Joomla\Registry\Registry;
use Joomla\Utilities\IpHelper;

// phpcs:disable PSR1.Files.SideEffects
\defined('_JEXEC') or die;
// phpcs:enable PSR1.Files.SideEffects

final class HomeAssistant extends CMSPlugin implements SubscriberInterface, DatabaseAwareInterface
{
    use DatabaseAwareTrait;

    /** The plugin's version, sent with every event. */
    public const VERSION = '1.0.0';

    /** Article state values and the events they make. */
    private const STATE_EVENTS = [
        1  => 'article_published',
        0  => 'article_unpublished',
        2  => 'article_archived',
        -2 => 'article_trashed',
    ];

    /** The longest text sent from a form or an article title. */
    private const MAX_TEXT = 1000;

    /** At most this many article IDs and titles are sent for one state change. */
    private const MAX_ITEMS = 20;

    /** @var boolean  Loads the plugin's language files (the test message after saving its settings). */
    protected $autoloadLanguage = true;

    /** @var array<int, array<string, mixed>>  Events waiting to be sent at the end of the request. */
    private array $queue = [];

    /** @var boolean  The shutdown function that sends the queue is registered. */
    private bool $shutdownRegistered = false;

    /** @var boolean  The log file's logger is added. */
    private static bool $loggerAdded = false;

    public static function getSubscribedEvents(): array
    {
        return [
            'onUserAfterLogin'          => 'onUserAfterLogin',
            'onUserLoginFailure'        => 'onUserLoginFailure',
            'onUserLogout'              => 'onUserLogout',
            'onUserAfterSave'           => 'onUserAfterSave',
            'onUserAfterDelete'         => 'onUserAfterDelete',
            'onContentAfterSave'        => 'onContentAfterSave',
            'onContentChangeState'      => 'onContentChangeState',
            'onContentAfterDelete'      => 'onContentAfterDelete',
            'onSubmitContact'           => 'onSubmitContact',
            'onJoomlaAfterUpdate'       => 'onJoomlaAfterUpdate',
            'onExtensionAfterInstall'   => 'onExtensionAfterInstall',
            'onExtensionAfterUpdate'    => 'onExtensionAfterUpdate',
            'onExtensionAfterUninstall' => 'onExtensionAfterUninstall',
            'onExtensionAfterSave'      => 'onExtensionAfterSave',
            'onApplicationAfterSave'    => 'onApplicationAfterSave',
        ];
    }

    // ---- Sign-ins ------------------------------------------------------------------------------------------------

    public function onUserAfterLogin(AfterLoginEvent $event): void
    {
        $client = $this->client();

        if (!$this->wanted('ev_login') || !$this->loginClientWanted($client)) {
            return;
        }

        $user = $event->getOptions()['user'] ?? null;

        $this->queue('login', [
            'user_id'  => (int) ($user->id ?? 0),
            'username' => (string) ($user->username ?? ''),
            'name'     => (string) ($user->name ?? ''),
            'client'   => $client,
            'ip'       => $this->ip(),
        ]);
    }

    public function onUserLoginFailure(LoginFailureEvent $event): void
    {
        $client = $this->client();

        if (!$this->wanted('ev_login_failed') || !$this->loginClientWanted($client)) {
            return;
        }

        $response = $event->getAuthenticationResponse();

        $this->queue('login_failed', [
            'username' => $this->text($response['username'] ?? ''),
            'reason'   => $this->text($response['error_message'] ?? ''),
            'client'   => $client,
            'ip'       => $this->ip(),
        ]);
    }

    public function onUserLogout(LogoutEvent $event): void
    {
        $client = $this->client();

        if (!$this->wanted('ev_logout', false) || !$this->loginClientWanted($client)) {
            return;
        }

        $user = $event->getParameters();

        $this->queue('logout', [
            'user_id'  => (int) ($user['id'] ?? 0),
            'username' => (string) ($user['username'] ?? ''),
            'client'   => $client,
            'ip'       => $this->ip(),
        ]);
    }

    // ---- Users ---------------------------------------------------------------------------------------------------

    public function onUserAfterSave(UserAfterSaveEvent $event): void
    {
        if (!$this->wanted('ev_users') || !$event->getIsNew() || !$event->getSavingResult()) {
            return;
        }

        $user     = $event->getUser();
        $identity = $this->getApplication()->getIdentity();

        // Nobody signed in: the visitor registered themself. Otherwise an administrator added the account.
        $self = !$identity || !$identity->id;

        $this->queue($self ? 'user_registered' : 'user_added', [
            'user_id'          => (int) ($user['id'] ?? 0),
            'username'         => (string) ($user['username'] ?? ''),
            'name'             => (string) ($user['name'] ?? ''),
            'blocked'          => (bool) ($user['block'] ?? false),
            'needs_activation' => !empty($user['activation']),
            'by'               => $self ? '' : (string) $identity->username,
            'client'           => $this->client(),
            'ip'               => $this->ip(),
        ]);
    }

    public function onUserAfterDelete(UserAfterDeleteEvent $event): void
    {
        if (!$this->wanted('ev_users') || !$event->getDeletingResult()) {
            return;
        }

        $user = $event->getUser();

        $this->queue('user_deleted', [
            'user_id'  => (int) ($user['id'] ?? 0),
            'username' => (string) ($user['username'] ?? ''),
            'name'     => (string) ($user['name'] ?? ''),
            'by'       => $this->actor(),
        ]);
    }

    // ---- Articles ------------------------------------------------------------------------------------------------

    public function onContentAfterSave(AfterSaveEvent $event): void
    {
        if (!$this->wanted('ev_content') || $event->getContext() !== 'com_content.article') {
            return;
        }

        $article = $event->getItem();

        $this->queue($event->getIsNew() ? 'article_added' : 'article_updated', [
            'article_id'  => (int) ($article->id ?? 0),
            'title'       => $this->text($article->title ?? ''),
            'alias'       => (string) ($article->alias ?? ''),
            'state'       => $this->stateName((int) ($article->state ?? 0)),
            'featured'    => (bool) ($article->featured ?? false),
            'category_id' => (int) ($article->catid ?? 0),
            'by'          => $this->actor(),
            'client'      => $this->client(),
        ]);
    }

    public function onContentChangeState(AfterChangeStateEvent $event): void
    {
        if (!$this->wanted('ev_content') || $event->getContext() !== 'com_content.article') {
            return;
        }

        $type = self::STATE_EVENTS[$event->getValue()] ?? null;

        if ($type === null) {
            return;
        }

        $ids    = array_slice(array_map('intval', $event->getPks()), 0, self::MAX_ITEMS);
        $titles = $this->articleTitles($ids);
        $data   = [
            'article_ids' => $ids,
            'titles'      => array_values($titles),
            'count'       => \count($event->getPks()),
            'by'          => $this->actor(),
            'client'      => $this->client(),
        ];

        if (\count($ids) === 1) {
            $data['article_id'] = $ids[0];
            $data['title']      = $titles[$ids[0]] ?? '';
        }

        $this->queue($type, $data);
    }

    public function onContentAfterDelete(AfterDeleteEvent $event): void
    {
        if (!$this->wanted('ev_content') || $event->getContext() !== 'com_content.article') {
            return;
        }

        $article = $event->getItem();

        $this->queue('article_deleted', [
            'article_id' => (int) ($article->id ?? 0),
            'title'      => $this->text($article->title ?? ''),
            'by'         => $this->actor(),
            'client'     => $this->client(),
        ]);
    }

    // ---- Contact form --------------------------------------------------------------------------------------------

    public function onSubmitContact(SubmitContactEvent $event): void
    {
        if (!$this->wanted('ev_contact')) {
            return;
        }

        $contact = $event->getContact();
        $data    = $event->getData();
        $message = $this->params->get('contact_message', 1)
            ? $this->text($data['contact_message'] ?? '')
            : '';

        $this->queue('contact_submitted', [
            'contact'    => $this->text($contact->name ?? ''),
            'from_name'  => $this->text($data['contact_name'] ?? ''),
            'from_email' => $this->text($data['contact_email'] ?? ''),
            'subject'    => $this->text($data['contact_subject'] ?? ''),
            'message'    => $message,
            'ip'         => $this->ip(),
        ]);
    }

    // ---- System --------------------------------------------------------------------------------------------------

    public function onJoomlaAfterUpdate(Event $event): void
    {
        if (!$this->wanted('ev_system')) {
            return;
        }

        $arguments = array_values($event->getArguments());

        $this->queue('joomla_updated', [
            'old_version' => (string) ($arguments[0] ?? ''),
            'version'     => \defined('JVERSION') ? JVERSION : '',
            'by'          => $this->actor(),
        ]);
    }

    public function onExtensionAfterInstall(AfterInstallEvent $event): void
    {
        $this->extensionEvent('extension_installed', $event->getInstaller(), (int) $event->getEid());
    }

    public function onExtensionAfterUpdate(AfterUpdateEvent $event): void
    {
        $this->extensionEvent('extension_updated', $event->getInstaller(), (int) $event->getEid());
    }

    public function onExtensionAfterUninstall(AfterUninstallEvent $event): void
    {
        if ($event->getRemoved()) {
            $this->extensionEvent('extension_uninstalled', $event->getInstaller(), (int) $event->getEid());
        }
    }

    public function onApplicationAfterSave(AfterSaveConfigurationEvent $event): void
    {
        if (!$this->wanted('ev_system')) {
            return;
        }

        $config = $event->getConfiguration();

        $this->queue('config_saved', [
            'offline' => (bool) $config->get('offline'),
            'debug'   => (bool) $config->get('debug'),
            'by'      => $this->actor(),
            'client'  => $this->client(),
        ]);
    }

    /**
     * Saving this plugin's own settings sends a test event at once, and says whether Home Assistant took it.
     */
    public function onExtensionAfterSave(AfterSaveEvent $event): void
    {
        if ($event->getContext() !== 'com_plugins.plugin') {
            return;
        }

        $item = $event->getItem();

        if (($item->element ?? '') !== 'homeassistant' || ($item->folder ?? '') !== 'system' || empty($item->enabled)) {
            return;
        }

        $params = new Registry($item->params ?? '{}');
        $app    = $this->getApplication();
        $url    = trim((string) $params->get('webhook_url', ''));

        if ($url === '') {
            return;
        }

        $error = $this->send(
            [$this->payload('test', ['by' => $this->actor(), 'plugin_version' => self::VERSION])],
            $params
        );

        if ($error === null) {
            $app->enqueueMessage($app->getLanguage()->_('PLG_SYSTEM_HOMEASSISTANT_TEST_OK'), 'message');
        } else {
            $app->enqueueMessage(
                \sprintf($app->getLanguage()->_('PLG_SYSTEM_HOMEASSISTANT_TEST_FAILED'), htmlspecialchars($error)),
                'warning'
            );
        }
    }

    /**
     * Sends the queued events. Called once, when PHP finishes the request.
     */
    public function flush(): void
    {
        $events      = $this->queue;
        $this->queue = [];

        if (!$events) {
            return;
        }

        // Under PHP-FPM, the visitor gets their page now; the events go out after.
        if (\function_exists('fastcgi_finish_request')) {
            fastcgi_finish_request();
        }

        $this->send($events, $this->params);
    }

    // ---- Helpers -------------------------------------------------------------------------------------------------

    private function extensionEvent(string $type, $installer, int $eid): void
    {
        if (!$this->wanted('ev_system') || !$installer) {
            return;
        }

        $manifest = $installer->get('manifest');

        if ($manifest === null) {
            return;
        }

        $this->queue($type, [
            'extension_id' => $eid,
            'name'         => $this->text((string) $manifest->name),
            'type'         => (string) $manifest->attributes()->type,
            'version'      => (string) $manifest->version,
            'by'           => $this->actor(),
        ]);
    }

    private function wanted(string $param, bool $default = true): bool
    {
        if (trim((string) $this->params->get('webhook_url', '')) === '') {
            return false;
        }

        return (bool) $this->params->get($param, $default ? 1 : 0);
    }

    /** The application's name: site, administrator, api or cli. */
    private function client(): string
    {
        try {
            return (string) $this->getApplication()->getName();
        } catch (\Throwable) {
            return '';
        }
    }

    /** Sign-ins through the API (Home Assistant's own polls among them) are never sent. */
    private function loginClientWanted(string $client): bool
    {
        $which = (string) $this->params->get('login_clients', 'both');

        return match ($client) {
            'site'          => $which !== 'administrator',
            'administrator' => $which !== 'site',
            default         => false,
        };
    }

    private function ip(): string
    {
        try {
            return (string) IpHelper::getIp();
        } catch (\Throwable) {
            return '';
        }
    }

    /** The signed-in user's username, or "" for a visitor. */
    private function actor(): string
    {
        try {
            $identity = $this->getApplication()->getIdentity();

            return $identity && $identity->id ? (string) $identity->username : '';
        } catch (\Throwable) {
            return '';
        }
    }

    private function text($value): string
    {
        $text = trim(strip_tags((string) $value));

        return mb_strlen($text) > self::MAX_TEXT ? mb_substr($text, 0, self::MAX_TEXT) : $text;
    }

    private function stateName(int $state): string
    {
        return [1 => 'published', 0 => 'unpublished', 2 => 'archived', -2 => 'trashed'][$state] ?? (string) $state;
    }

    /**
     * @param   int[]  $ids
     *
     * @return  array<int, string>  id => title
     */
    private function articleTitles(array $ids): array
    {
        if (!$ids) {
            return [];
        }

        try {
            $db    = $this->getDatabase();
            $query = $db->createQuery()
                ->select($db->quoteName(['id', 'title']))
                ->from($db->quoteName('#__content'))
                ->whereIn($db->quoteName('id'), $ids, ParameterType::INTEGER);
            $rows  = $db->setQuery($query)->loadObjectList('id');
        } catch (\Throwable) {
            return [];
        }

        $titles = [];

        foreach ($ids as $id) {
            if (isset($rows[$id])) {
                $titles[$id] = $this->text($rows[$id]->title);
            }
        }

        return $titles;
    }

    /** @return  array<string, mixed> */
    private function payload(string $type, array $data): array
    {
        $app = $this->getApplication();

        return [
            'event'   => $type,
            'site'    => (string) $app->get('sitename', ''),
            'url'     => rtrim(Uri::root(), '/'),
            'time'    => gmdate('Y-m-d\TH:i:s\Z'),
            'version' => self::VERSION,
            'data'    => $data,
        ];
    }

    private function queue(string $type, array $data): void
    {
        $this->queue[] = $this->payload($type, $data);

        if (!$this->shutdownRegistered) {
            $this->shutdownRegistered = true;
            register_shutdown_function([$this, 'flush']);
        }
    }

    /**
     * Posts each event to the webhook. Returns null when all were taken, or the first error.
     *
     * @param   array<int, array<string, mixed>>  $events
     */
    private function send(array $events, Registry $params): ?string
    {
        $url     = trim((string) $params->get('webhook_url', ''));
        $verify  = (bool) $params->get('verify_ssl', 1);
        $timeout = max(1, min(10, (int) $params->get('timeout', 3)));
        $first   = null;

        if (!preg_match('#^https?://[^/]+/api/webhook/[A-Za-z0-9_-]+$#', $url)) {
            $first = 'the webhook address must look like http://<home-assistant>:8123/api/webhook/<id>';
            $this->log($first);

            return $first;
        }

        foreach ($events as $event) {
            $error = $this->post($url, json_encode($event, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE
                | JSON_INVALID_UTF8_SUBSTITUTE), $verify, $timeout);

            if ($error !== null) {
                $this->log(\sprintf('%s not sent: %s', $event['event'], $error));
                $first ??= $error;
            }
        }

        return $first;
    }

    private function post(string $url, string $body, bool $verify, int $timeout): ?string
    {
        $headers = [
            'Content-Type: application/json',
            'User-Agent: Joomla-HomeAssistant/' . self::VERSION,
        ];

        try {
            if (\function_exists('curl_init')) {
                $curl = curl_init($url);
                curl_setopt_array($curl, [
                    CURLOPT_POST           => true,
                    CURLOPT_POSTFIELDS     => $body,
                    CURLOPT_HTTPHEADER     => $headers,
                    CURLOPT_RETURNTRANSFER => true,
                    CURLOPT_FOLLOWLOCATION => false,
                    CURLOPT_CONNECTTIMEOUT => $timeout,
                    CURLOPT_TIMEOUT        => $timeout,
                    CURLOPT_SSL_VERIFYPEER => $verify,
                    CURLOPT_SSL_VERIFYHOST => $verify ? 2 : 0,
                ]);
                $result = curl_exec($curl);
                $status = (int) curl_getinfo($curl, CURLINFO_HTTP_CODE);
                $error  = $result === false ? curl_error($curl) : '';

                if ($error !== '') {
                    return $error;
                }
            } else {
                $context = stream_context_create([
                    'http' => [
                        'method'          => 'POST',
                        'header'          => implode("\r\n", $headers),
                        'content'         => $body,
                        'timeout'         => $timeout,
                        'ignore_errors'   => true,
                        'follow_location' => 0,
                    ],
                    'ssl' => ['verify_peer' => $verify, 'verify_peer_name' => $verify],
                ]);
                $result = @file_get_contents($url, false, $context);

                if ($result === false) {
                    return 'Home Assistant cannot be reached';
                }

                $status = 0;

                foreach ($http_response_header ?? [] as $line) {
                    if (preg_match('#^HTTP/\S+\s+(\d{3})#', $line, $m)) {
                        $status = (int) $m[1];
                    }
                }
            }
        } catch (\Throwable $e) {
            return $e->getMessage();
        }

        // Home Assistant answers 200 with an empty body to an unknown webhook, and to one called from outside its
        // LAN: only the integration's own {"ok": true} says the event was taken.
        if ($status >= 200 && $status < 300) {
            $answer = json_decode((string) $result, true);

            if (\is_array($answer) && ($answer['ok'] ?? false) === true) {
                return null;
            }

            return 'Home Assistant did not take it: check the webhook address (Reconfigure on the site in Home Assistant'
                . ' shows it), and that this server is on Home Assistant\'s network';
        }

        return match ($status) {
            405     => 'HTTP 405: Home Assistant refused the method',
            413     => 'HTTP 413: the event was too large',
            503     => 'HTTP 503: the Joomla integration is not loaded in Home Assistant',
            default => \sprintf('HTTP %d', $status),
        };
    }

    private function log(string $message): void
    {
        try {
            if (!self::$loggerAdded) {
                self::$loggerAdded = true;
                Log::addLogger(['text_file' => 'homeassistant.php'], Log::ALL, ['homeassistant']);
            }

            Log::add($message, Log::WARNING, 'homeassistant');
        } catch (\Throwable) {
            // Logging must never break the site.
        }
    }
}
