-- Transições unificadas: junction vira transitions; transição antiga (cor) vira intro/outro na marca.
-- Contrato: docs/contracts/2026-11-28-transitions.md (3.8). Só dados.

-- marca: transição antiga vira intro/outro; mistura desligada
UPDATE app_brands SET defaults = JSON_SET(defaults, '$.transitions',
  JSON_OBJECT('type','fade','duration',0,
    'intro', JSON_OBJECT('type','fade','duration', IF(JSON_EXTRACT(defaults,'$.transitions.enabled')=true, CAST(JSON_UNQUOTE(JSON_EXTRACT(defaults,'$.transitions.duration')) AS DECIMAL(4,2)), 0),'color','black'),
    'outro', JSON_OBJECT('type','fade','duration', IF(JSON_EXTRACT(defaults,'$.transitions.enabled')=true, CAST(JSON_UNQUOTE(JSON_EXTRACT(defaults,'$.transitions.duration')) AS DECIMAL(4,2)), 0),'color','black')))
WHERE JSON_CONTAINS_PATH(defaults,'one','$.transitions');
UPDATE app_brands SET defaults = JSON_REMOVE(defaults,'$.junction') WHERE JSON_CONTAINS_PATH(defaults,'one','$.junction');

-- conteúdos: remove transitions antigo (settings)
UPDATE app_contents SET request = JSON_REMOVE(request,'$.settings.transitions') WHERE JSON_CONTAINS_PATH(request,'one','$.settings.transitions');
UPDATE app_contents SET settings = JSON_REMOVE(settings,'$.transitions') WHERE JSON_CONTAINS_PATH(settings,'one','$.transitions');
UPDATE app_content_chapters SET settings = JSON_REMOVE(settings,'$.transitions') WHERE JSON_CONTAINS_PATH(settings,'one','$.transitions');

-- junction -> transitions (settings, capítulos e cenas dentro de request.scenes[])
UPDATE app_contents SET request = CAST(REPLACE(CAST(request AS CHAR), '"junction": ', '"transitions": ') AS JSON)
WHERE CAST(request AS CHAR) LIKE '%"junction": %';
UPDATE app_contents SET settings = JSON_REMOVE(JSON_SET(settings,'$.transitions',JSON_EXTRACT(settings,'$.junction')),'$.junction') WHERE JSON_CONTAINS_PATH(settings,'one','$.junction');
UPDATE app_content_chapters SET settings = JSON_REMOVE(JSON_SET(settings,'$.transitions',JSON_EXTRACT(settings,'$.junction')),'$.junction') WHERE JSON_CONTAINS_PATH(settings,'one','$.junction');

-- cenas: request.junction -> request.transitions (resolved v2 mantido; exige novo prepare)
UPDATE app_content_scenes SET request = JSON_REMOVE(JSON_SET(request,'$.transitions',JSON_EXTRACT(request,'$.junction')),'$.junction') WHERE JSON_CONTAINS_PATH(request,'one','$.junction');

UPDATE app_jobs SET type = 'render_transition' WHERE type = 'render_junction';
