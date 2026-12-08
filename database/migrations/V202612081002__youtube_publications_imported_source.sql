ALTER TABLE `app_brand_account_youtube_publications`
  MODIFY `content_id` int NULL COMMENT 'FK app_contents.id: conteúdo publicado. NULL = vídeo importado (source = imported).',
  ADD COLUMN `source` varchar(10) NOT NULL DEFAULT 'api' COMMENT 'api | imported. imported = vídeo postado fora da API, trazido pela coleta de métricas (sem content_id).' AFTER `content_id`,
  ADD UNIQUE KEY `app_byp_account_external_key` (`account_id`, `external_id`);
