-- Tema visual da marca base de teste (`default`), estilo Claude. Base: templates/themes/default.json (sem `id` e sem `logos`).
UPDATE `app_brands`
SET `theme` = JSON_OBJECT(
  'colors', JSON_OBJECT(
    'bg', '#FAF9F5',
    'surface', '#E8E6DC',
    'fg', '#141413',
    'muted', '#55524C',
    'accent', '#D97757',
    'on_accent', '#141413'
  ),
  'fonts', JSON_OBJECT(
    'title', 'assets/fonts/LibreBaskerville/LibreBaskerville-Bold.ttf',
    'body', 'assets/fonts/Inter/Inter-600.ttf',
    'label', 'assets/fonts/Inter/Inter-700.ttf'
  ),
  'values', JSON_OBJECT(
    'ease', 'out_cubic',
    'ease_exit', 'in_cubic',
    'ease_move', 'in_out_cubic',
    'dur_fast', 0.35,
    'dur_normal', 0.5,
    'dur_slow', 0.8,
    'handle', '@canal'
  ),
  'subtitle', JSON_OBJECT(
    'font', 'assets/fonts/Inter/Inter-600.ttf',
    'font_size', 58,
    'color', '#FFFFFF',
    'highlight_color', '#D97757',
    'stroke_color', '#101010',
    'stroke_width', 4,
    'style', 'classic',
    'max_words', 3
  ),
  'extras', JSON_ARRAY(
    JSON_OBJECT(
      'id', 'brand_handle',
      'type', 'text_box',
      'text', '{{theme.handle}}',
      'font', '{{fonts.label}}',
      'font_size', 34,
      'min_font_size', 30,
      'max_lines', 1,
      'max_height', 100,
      'color', '{{colors.muted}}',
      'padding', 12,
      'placement', JSON_OBJECT('anchor', JSON_ARRAY('center', 20))
    )
  )
)
WHERE `slug` = 'default';
