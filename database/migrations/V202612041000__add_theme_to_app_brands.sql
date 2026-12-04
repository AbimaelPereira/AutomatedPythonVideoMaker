ALTER TABLE app_brands
  ADD COLUMN theme JSON NULL
    COMMENT 'Tema visual da marca (colors, fonts, subtitle, values, extras); mesmo formato de templates/themes/*.json'
    AFTER defaults;
