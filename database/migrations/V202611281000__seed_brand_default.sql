-- Marca base de teste (tema visual estilo Claude). Todo teste usa esta marca (slug `default`).
INSERT INTO `app_brands` (`slug`, `name`, `description`, `defaults`) VALUES (
  'default',
  'Default',
  'Marca base de teste. Tema Claude: fundo creme, laranja terracota, serifada. Usar em todo teste.',
  JSON_OBJECT(
    'tts', JSON_OBJECT('provider', 'edge', 'voice', 'pt-BR-AntonioNeural'),
    'subtitle', JSON_OBJECT(
      'enabled', TRUE,
      'font', 'assets/fonts/LibreBaskerville/LibreBaskerville-Bold.ttf',
      'font_size', 64,
      'color', '#F5F4ED',
      'highlight_color', '#D97757',
      'stroke_color', '#1F1E1D',
      'stroke_width', 3
    ),
    'background', JSON_OBJECT(
      'visual', JSON_OBJECT('type', 'color', 'color', '#F5F4ED'),
      'audio', JSON_OBJECT('type', 'directory', 'source', 'assets/music/inspiration', 'volume', 0.12)
    ),
    'transitions', JSON_OBJECT('enabled', TRUE, 'type', 'fade', 'duration', 0.4),
    'placement', JSON_OBJECT('safe_area', JSON_OBJECT('top', 120, 'bottom', 240, 'side', 60))
  )
);
