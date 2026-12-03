ALTER TABLE `app_brand_account_youtube_publications`
  ADD COLUMN `approval` varchar(10) NOT NULL DEFAULT 'required' COMMENT 'required|auto' AFTER `status`;

ALTER TABLE `app_brand_account_instagram_publications`
  ADD COLUMN `approval` varchar(10) NOT NULL DEFAULT 'required' COMMENT 'required|auto' AFTER `status`;
