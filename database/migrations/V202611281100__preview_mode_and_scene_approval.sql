ALTER TABLE `app_contents`
  ADD COLUMN `preview_mode` varchar(10) NOT NULL DEFAULT 'auto'
    COMMENT 'none | auto | approve. Copiado do pedido. approve = render_video da cena espera approved_at. A API valida.' AFTER `type`;

UPDATE `app_contents`
  SET `preview_mode` = CASE
    WHEN `type` = 'image' THEN 'none'
    WHEN JSON_EXTRACT(`request`, '$.preview') = true THEN 'auto'
    ELSE 'none' END;

ALTER TABLE `app_content_scenes`
  ADD COLUMN `approved_at` datetime(3) DEFAULT NULL
    COMMENT 'Quando o preview da cena foi aprovado (só preview_mode=approve). NULL = aguardando. Zerado ao refazer a cena.' AFTER `preview_key`,
  MODIFY `status` varchar(20) NOT NULL DEFAULT 'pending'
    COMMENT 'pending | preparing | prepared | previewed | awaiting_approval | rendering | rendered | failed. Derivado dos jobs + approved_at. A API valida.';

ALTER TABLE `app_contents`
  MODIFY `status` varchar(20) NOT NULL DEFAULT 'queued'
    COMMENT 'queued | preparing | prepared | awaiting_approval | rendering | rendered | failed. Derivado dos jobs + aprovação. A API valida.';
