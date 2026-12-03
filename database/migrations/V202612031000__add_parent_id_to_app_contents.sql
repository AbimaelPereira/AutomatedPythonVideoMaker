ALTER TABLE `app_contents`
  ADD COLUMN `parent_id` int NULL COMMENT 'Conteúdo pai (thumb image -> video). 1 nível, mesma marca.' AFTER `brand_id`,
  ADD KEY `app_contents_parent_id_idx` (`parent_id`),
  ADD CONSTRAINT `app_contents_parent_id_fkey` FOREIGN KEY (`parent_id`) REFERENCES `app_contents` (`id`) ON DELETE CASCADE;
