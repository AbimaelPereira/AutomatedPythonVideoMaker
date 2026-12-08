CREATE TABLE `app_youtube_metrics_syncs` (
  `id` int NOT NULL AUTO_INCREMENT,
  `uid` char(26) NOT NULL COMMENT 'ULID público. Único.',
  `brand_id` int NOT NULL COMMENT 'FK app_brands.id.',
  `account_id` int NULL COMMENT 'FK app_brand_account_youtube.id. NULL = todas as contas ativas da marca.',
  `status` varchar(20) NOT NULL DEFAULT 'pending' COMMENT 'pending | running | done | failed.',
  `total` int NULL COMMENT 'Publicações a sincronizar; preenchido na 1ª volta do worker.',
  `processed` int NOT NULL DEFAULT 0 COMMENT 'Publicações já tratadas (com ou sem erro).',
  `errors` int NOT NULL DEFAULT 0 COMMENT 'Publicações com sync_error nesta execução.',
  `last_publication_id` int NULL COMMENT 'Cursor: última publicação tratada (id).',
  `error` text NULL COMMENT 'Erro que abortou o run (ex.: conta desconectada).',
  `started_at` datetime(3) NULL COMMENT 'UTC. Início (1ª volta).',
  `finished_at` datetime(3) NULL COMMENT 'UTC. Fim (done/failed).',
  `created_at` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  UNIQUE KEY `app_yms_uid_key` (`uid`),
  KEY `app_yms_status_created_idx` (`status`, `created_at`),
  KEY `app_yms_brand_idx` (`brand_id`),
  CONSTRAINT `app_yms_brand_fkey` FOREIGN KEY (`brand_id`) REFERENCES `app_brands` (`id`) ON DELETE CASCADE,
  CONSTRAINT `app_yms_account_fkey` FOREIGN KEY (`account_id`) REFERENCES `app_brand_account_youtube` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Execução manual de sincronização de métricas YouTube por marca.';
