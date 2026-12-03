ALTER TABLE `app_brand_account_youtube`
  MODIFY `access_token` text NULL COMMENT 'criptografado (Fernet, APP_SECRET_KEY)',
  MODIFY `refresh_token` text NULL COMMENT 'criptografado (Fernet, APP_SECRET_KEY)';

ALTER TABLE `app_brand_account_instagram`
  MODIFY `access_token` text NULL COMMENT 'criptografado (Fernet, APP_SECRET_KEY)',
  ADD COLUMN `token_refreshed_at` datetime(3) NULL COMMENT 'Última renovação do access_token.',
  ADD COLUMN `publisher_synced_at` datetime(3) NULL COMMENT 'última vez que o token foi enviado ao publisher';
