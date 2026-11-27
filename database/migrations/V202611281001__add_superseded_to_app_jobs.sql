-- Refazer cena cria jobs novos; os antigos ficam como histórico (status `superseded`).
-- Retry: `attempts` (já existe) conta tentativas; worker tenta até 2 vezes antes de `failed`.
ALTER TABLE `app_jobs`
  ADD COLUMN `superseded_by` int DEFAULT NULL COMMENT 'FK app_jobs.id: job novo que substituiu este (refazer cena/reprocessar). NULL = job vigente.' AFTER `scene_id`,
  ADD KEY `app_jobs_superseded_by_idx` (`superseded_by`),
  ADD CONSTRAINT `app_jobs_superseded_by_fkey` FOREIGN KEY (`superseded_by`) REFERENCES `app_jobs` (`id`) ON DELETE SET NULL,
  MODIFY `status` varchar(20) NOT NULL DEFAULT 'pending' COMMENT 'pending | running | done | failed | superseded. Só jobs com superseded_by NULL contam no status do conteúdo.',
  MODIFY `attempts` int NOT NULL DEFAULT '0' COMMENT 'Tentativas feitas. Worker refaz sozinho até 2; depois fica failed e libera reprocesso manual.';
