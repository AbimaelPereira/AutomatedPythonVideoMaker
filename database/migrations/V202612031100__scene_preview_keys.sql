ALTER TABLE `app_content_scenes`
  ADD COLUMN `preview_keys` json DEFAULT NULL
    COMMENT 'Chaves dos 3 PNGs do preview da cena de vídeo, em ordem: início (15%), meio (50%), fim (85%). NULL = sem preview ou preview antigo (só preview_key).'
    AFTER `preview_key`;
