<?php

/**
 * System - Home Assistant: the plugin's service provider.
 *
 * Copyright (c) 2026 Cassar & Son Industries L.L.C.
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

// phpcs:disable PSR1.Files.SideEffects
\defined('_JEXEC') or die;
// phpcs:enable PSR1.Files.SideEffects

use CassarSon\Plugin\System\HomeAssistant\Extension\HomeAssistant;
use Joomla\CMS\Extension\PluginInterface;
use Joomla\CMS\Factory;
use Joomla\CMS\Plugin\PluginHelper;
use Joomla\Database\DatabaseInterface;
use Joomla\DI\Container;
use Joomla\DI\ServiceProviderInterface;

return new class () implements ServiceProviderInterface {
    public function register(Container $container): void
    {
        $container->set(
            PluginInterface::class,
            $container->lazy(HomeAssistant::class, function (Container $container) {
                $plugin = new HomeAssistant((array) PluginHelper::getPlugin('system', 'homeassistant'));
                $plugin->setApplication(Factory::getApplication());
                $plugin->setDatabase($container->get(DatabaseInterface::class));

                return $plugin;
            })
        );
    }
};
