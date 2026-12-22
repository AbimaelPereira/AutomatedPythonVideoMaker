# Capacidades do pedido de conteúdo

Gerado por `api/scripts/gen_capacidades.py` a partir de `ContentRequest` e dos catálogos. Não editar à mão.
Regras cruzadas (ex.: `type=image` recusa `tts`; `narration` + `duration` = 422) não aparecem aqui: ver `docs/content-request.md`.

## ContentRequest

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `title` | string | sim | — | minLength=`1`; maxLength=`255` |  |
| `type` | literal `"video"`, `"image"` | não | `"video"` |  |  |
| `preview` | literal `"none"`, `"auto"`, `"approve"` | não | `"auto"` |  |  |
| `output` | [Output](#output) | não | — |  |  |
| `settings` | [Settings](#settings) \| null | não | `null` |  |  |
| `scenes` | array[[Scene](#scene)] \| null | não | `null` | minItems=`1` |  |
| `chapters` | array[[Chapter](#chapter)] \| null | não | `null` | minItems=`1` |  |
| `parent_uid` | string \| null | não | `null` |  |  |
| `thumbnail` | [Thumbnail](#thumbnail) \| null | não | `null` |  |  |
| `publish` | [PublishBlock](#publishblock) \| null | não | `null` |  |  |

## Output

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `ratio` | literal `"9:16"`, `"16:9"`, `"1:1"`, `"4:5"`, `"2:3"` | não | `"9:16"` |  |  |
| `quality` | literal `"low"`, `"medium"`, `"high"` | não | `"high"` |  |  |

## Scene

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `tts` | [Tts](#tts) \| null | não | `null` |  |  |
| `subtitle` | [Subtitle](#subtitle) \| null | não | `null` |  |  |
| `background` | [Background](#background) \| null | não | `null` |  |  |
| `transitions` | [Transitions](#transitions) \| null | não | `null` |  |  |
| `placement` | [GlobalPlacement](#globalplacement) \| null | não | `null` |  |  |
| `audio` | [AudioSettings](#audiosettings) \| null | não | `null` |  |  |
| `narration_fx` | [NarrationFx](#narrationfx) \| null | não | `null` |  |  |
| `narration` | string \| null | não | `null` |  |  |
| `duration` | number \| null | não | `null` | exclusiveMinimum=`0` |  |
| `visual_elements` | array[[VisualElement](#visualelement)] \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `filters` | array[string] \| null | não | `null` |  |  |
| `sfx` | array[[Sfx](#sfx)] \| null | não | `null` |  |  |

## Settings

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `tts` | [Tts](#tts) \| null | não | `null` |  |  |
| `subtitle` | [Subtitle](#subtitle) \| null | não | `null` |  |  |
| `background` | [Background](#background) \| null | não | `null` |  |  |
| `transitions` | [Transitions](#transitions) \| null | não | `null` |  |  |
| `placement` | [GlobalPlacement](#globalplacement) \| null | não | `null` |  |  |
| `audio` | [AudioSettings](#audiosettings) \| null | não | `null` |  |  |
| `narration_fx` | [NarrationFx](#narrationfx) \| null | não | `null` |  |  |

## Transitions


Mistura entre cenas + intro/outro. `duration`/`flash_frames`/`intro`/`outro` só no nível do conteúdo; `type` governa N -> N+1.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `type` | string \| null | não | `null` |  |  |
| `duration` | number \| null | não | `null` | minimum=`0`; maximum=`2` |  |
| `flash_frames` | integer \| null | não | `null` | minimum=`0`; maximum=`2` |  |
| `intro` | [TransitionEdge](#transitionedge) \| null | não | `null` |  |  |
| `outro` | [TransitionEdge](#transitionedge) \| null | não | `null` |  |  |

### TransitionEdge

Intro (início da 1ª cena) ou outro (fim da última) contra cor.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `type` | string \| null | não | `null` |  |  |
| `duration` | number \| null | não | `null` | minimum=`0`; maximum=`2` |  |
| `color` | string \| null | não | `null` |  |  |

## Motion

### Animation

Animação de elemento (objeto). `in`/`out`: nome do catálogo do motor; `duration` em segundos.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `in` | string \| null | não | `null` |  |  |
| `out` | string \| null | não | `null` |  |  |
| `duration` | number \| null | não | `null` | exclusiveMinimum=`0` |  |

### MotionPreset

Preset de cena/elemento `{type, intensity}` (os 6 do studio).

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `type` | string | sim | — |  |  |
| `intensity` | number \| null | não | `null` | minimum=`0` |  |

### MotionAnchor

Âncora de tempo: exatamente um entre word(+nth), word_index, phrase, sentence, after/at_end_of.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `word` | string \| null | não | `null` | minLength=`1` |  |
| `nth` | integer \| null | não | `null` | minimum=`1` |  |
| `word_index` | integer \| null | não | `null` | minimum=`0` |  |
| `phrase` | string \| null | não | `null` | minLength=`1` |  |
| `sentence` | integer \| null | não | `null` | minimum=`1` |  |
| `after` | string \| null | não | `null` |  |  |
| `at_end_of` | string \| null | não | `null` |  |  |
| `offset` | number \| null | não | `null` |  |  |
| `align` | literal `"start"`, `"center"`, `"end"` \| null | não | `null` |  |  |

### MotionAction
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `name` | string \| null | não | `null` | minLength=`1` |  |
| `at` | number \| [MotionAnchor](#motionanchor) \| null | não | `null` | minimum=`0` |  |
| `until` | number \| [MotionAnchor](#motionanchor) \| null | não | `null` | minimum=`0` |  |
| `duration` | number \| null | não | `null` | minimum=`0` |  |
| `ease` | string \| null | não | `null` |  |  |
| `preset` | string \| null | não | `null` |  |  |
| `tracks` | object \| null | não | `null` |  |  |
| `hold` | boolean | não | `true` |  |  |
| `loop` | boolean | não | `false` |  |  |
| `sfx` | string \| [ActionSfxObj](#actionsfxobj) \| literal `false` \| null | não | `null` |  |  |

### MotionActions

Motion por ações com keyframes. `stagger` só na cena; `stagger_group`/`visible` só em elemento.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `default_ease` | string \| null | não | `null` |  |  |
| `default_duration` | number \| null | não | `null` | minimum=`0` |  |
| `on_missing` | literal `"strict"`, `"proportional"`, `"start"`, `"skip"` \| null | não | `null` |  |  |
| `visible` | [MotionVisible](#motionvisible) \| null | não | `null` |  |  |
| `stagger_group` | string \| null | não | `null` | minLength=`1` |  |
| `stagger` | number \| null | não | `null` | minimum=`0` |  |
| `actions` | array[[MotionAction](#motionaction)] | não | — |  |  |

### MotionVisible
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `from` | number \| [MotionAnchor](#motionanchor) \| null | não | `null` | minimum=`0` |  |
| `to` | number \| [MotionAnchor](#motionanchor) \| null | não | `null` | minimum=`0` |  |

### ActionSfxObj
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `source` | string | sim | — |  |  |
| `volume` | number \| null | não | `null` | minimum=`0`; maximum=`1` |  |
| `offset` | number | não | `0.0` |  |  |

## VisualElement

### VisualTextBox
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `min_font_size` | integer \| null | não | `null` | minimum=`6`; maximum=`500` |  |
| `max_lines` | integer \| null | não | `null` | minimum=`1`; maximum=`20` |  |
| `max_height` | string \| integer \| null | não | `null` | pattern=`^(100(\.0+)?\|[1-9]?[0-9](\.[0-9]+)?)%$`; exclusiveMinimum=`0` |  |
| `type` | literal `"text_box"` | sim | — |  |  |
| `text` | string | sim | — |  |  |
| `font` | string \| null | não | `null` |  |  |
| `font_size` | integer \| null | não | `null` | exclusiveMinimum=`0` |  |
| `color` | string \| null | não | `null` |  |  |
| `background_color` | string \| null | não | `null` |  |  |
| `padding` | integer \| null | não | `null` | minimum=`0` |  |
| `radius` | integer \| null | não | `null` | minimum=`0` |  |
| `align` | literal `"left"`, `"center"`, `"right"` \| null | não | `null` |  |  |
| `stroke_color` | string \| null | não | `null` |  |  |
| `stroke_width` | integer \| null | não | `null` | minimum=`0` |  |
| `italic` | boolean \| null | não | `null` |  |  |

### VisualTextReveal

Texto revelado por letra/palavra (fade + blur + subida). Defaults por `unit` são aplicados no prepare.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `min_font_size` | integer \| null | não | `null` | minimum=`6`; maximum=`500` |  |
| `max_lines` | integer \| null | não | `null` | minimum=`1`; maximum=`20` |  |
| `max_height` | string \| integer \| null | não | `null` | pattern=`^(100(\.0+)?\|[1-9]?[0-9](\.[0-9]+)?)%$`; exclusiveMinimum=`0` |  |
| `type` | literal `"text_reveal"` | sim | — |  |  |
| `text` | string | sim | — | minLength=`1` |  |
| `unit` | literal `"letter"`, `"word"` | não | `"word"` |  |  |
| `reveal_start` | number \| [MotionAnchor](#motionanchor) \| null | não | `null` | minimum=`0` |  |
| `stagger_frames` | number \| null | não | `null` | minimum=`0` |  |
| `unit_duration_frames` | integer \| null | não | `null` | minimum=`1`; maximum=`30` |  |
| `blur_from` | number \| null | não | `null` | minimum=`0`; maximum=`40` |  |
| `rise_px` | number \| null | não | `null` | minimum=`-200`; maximum=`200` |  |
| `ease` | string \| null | não | `null` |  |  |
| `shadow` | [TextRevealShadow](#textrevealshadow) \| null | não | `null` |  |  |
| `font` | string \| null | não | `null` |  |  |
| `font_size` | integer \| null | não | `null` | exclusiveMinimum=`0` |  |
| `color` | string \| null | não | `null` |  |  |
| `align` | literal `"left"`, `"center"`, `"right"` \| null | não | `null` |  |  |
| `stroke_color` | string \| null | não | `null` |  |  |
| `stroke_width` | integer \| null | não | `null` | minimum=`0` |  |
| `italic` | boolean \| null | não | `null` |  |  |

### VisualHighlight

Retângulo marca-texto (cor sólida, borda suave); revelado por `reveal_x` (preset `highlight_wipe`).

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `type` | literal `"highlight"` | sim | — |  |  |
| `color` | string | sim | — |  |  |
| `padding` | integer \| null | não | `null` | minimum=`0`; maximum=`200` |  |
| `rotation` | number \| null | não | `null` | minimum=`-5`; maximum=`5` |  |
| `softness` | number \| null | não | `null` | minimum=`0`; maximum=`10` |  |
| `radius` | integer \| null | não | `null` | minimum=`0`; maximum=`100` |  |
| `opacity` | number \| null | não | `null` | minimum=`0`; maximum=`1` |  |
| `text` | string \| null | não | `null` | minLength=`1` |  |
| `font` | string \| null | não | `null` |  |  |
| `font_size` | integer \| null | não | `null` | exclusiveMinimum=`0` |  |
| `italic` | boolean \| null | não | `null` |  |  |

### VisualProgressBar

Barra que enche de `from` a `to`. `start` = início do enchimento (segundos ou âncora de fala).

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| [MotionAnchor](#motionanchor) \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `type` | literal `"progress_bar"` | sim | — |  |  |
| `from` | number | não | `0.0` | minimum=`0`; maximum=`1` |  |
| `to` | number | não | `1.0` | minimum=`0`; maximum=`1` |  |
| `duration` | number \| null | não | `null` | minimum=`0.05`; maximum=`30` |  |
| `ease` | string \| null | não | `null` |  |  |
| `height` | integer \| null | não | `null` | minimum=`2`; maximum=`200` |  |
| `radius` | integer \| null | não | `null` | minimum=`0` |  |
| `color` | string \| null | não | `null` |  |  |
| `track_color` | string \| null | não | `null` |  |  |
| `percent` | boolean | não | `false` |  |  |
| `percent_style` | [PercentStyle](#percentstyle) \| null | não | `null` |  |  |

### VisualHtml
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `type` | literal `"html"` | sim | — |  |  |
| `html` | string \| null | não | `null` |  |  |
| `template` | string \| null | não | `null` |  |  |
| `data` | object \| null | não | `null` |  |  |
| `animated` | boolean | não | `false` |  |  |
| `sync` | object \| null | não | `null` |  |  |
| `fps` | integer \| null | não | `null` | minimum=`1`; maximum=`60` |  |
| `transparent` | boolean \| null | não | `null` |  |  |

### VisualIcon
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `type` | literal `"icon"` | sim | — |  |  |
| `name` | string | sim | — | pattern=`^[a-z0-9]+(-[a-z0-9]+)*:[a-z0-9]+(-[a-z0-9]+)*$` |  |
| `color` | string \| null | não | `null` |  |  |
| `size` | integer \| null | não | `null` | exclusiveMinimum=`0` |  |

### VisualImage
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `aspect` | string \| null | não | `null` | pattern=`^[1-9]\d*:[1-9]\d*$` |  |
| `focus` | literal `"center"`, `"face"` \| null | não | `null` |  |  |
| `type` | literal `"image"` | sim | — |  |  |
| `source` | string | sim | — |  |  |

### VisualDirectory
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `type` | literal `"directory"` | sim | — |  |  |
| `source` | string | sim | — |  |  |
| `fill` | [Fill](#fill) \| null | não | `null` |  |  |

### VisualRemoteAsset
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `aspect` | string \| null | não | `null` | pattern=`^[1-9]\d*:[1-9]\d*$` |  |
| `focus` | literal `"center"`, `"face"` \| null | não | `null` |  |  |
| `type` | literal `"remote_asset"` | sim | — |  |  |
| `slug` | string | sim | — | minLength=`1` |  |

### VisualAi
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `aspect` | string \| null | não | `null` | pattern=`^[1-9]\d*:[1-9]\d*$` |  |
| `focus` | literal `"center"`, `"face"` \| null | não | `null` |  |  |
| `type` | literal `"ai"` | sim | — |  |  |
| `prompt` | string | sim | — |  |  |
| `content_type` | literal `"image"`, `"video"` | não | `"image"` |  |  |
| `provider` | string \| null | não | `null` |  |  |
| `params` | object \| null | não | `null` |  |  |

### VisualParent

Asset de uma cena do conteúdo pai (só em thumb). Vira imagem comum no prepare.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `type` | literal `"parent"` | sim | — |  |  |
| `scene` | integer | sim | — | minimum=`1` |  |
| `asset` | literal `"background"`, `"element"` | sim | — |  |  |
| `index` | integer \| null | não | `null` | minimum=`0` |  |
| `at` | number \| null | não | `null` | minimum=`0` |  |

### VisualCounter

Número animado from -> to (valores calculados no prepare; o studio só desenha).

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `placement` | [VisualPlacement](#visualplacement) \| null | não | `null` |  |  |
| `start` | number \| null | não | `null` | minimum=`0` |  |
| `end` | number \| null | não | `null` | minimum=`0` |  |
| `animation` | string \| [Animation](#animation) \| null | não | `null` |  |  |
| `motion` | [MotionPreset](#motionpreset) \| [MotionActions](#motionactions) \| null | não | `null` |  |  |
| `min_font_size` | integer \| null | não | `null` | minimum=`6`; maximum=`500` |  |
| `type` | literal `"counter"` | sim | — |  |  |
| `from` | number | sim | — |  |  |
| `to` | number | sim | — |  |  |
| `count_start` | number \| [MotionAnchor](#motionanchor) \| null | não | `null` | minimum=`0` |  |
| `duration` | number \| null | não | `null` | minimum=`0` |  |
| `ease` | string \| null | não | `null` |  |  |
| `steps` | integer \| null | não | `null` | minimum=`1`; maximum=`60` |  |
| `format` | [CounterFormat](#counterformat) \| null | não | `null` |  |  |
| `sfx` | string \| [CounterSfx](#countersfx) \| literal `false` \| null | não | `null` |  |  |
| `font` | string \| null | não | `null` |  |  |
| `font_size` | integer \| null | não | `null` | exclusiveMinimum=`0` |  |
| `color` | string \| null | não | `null` |  |  |
| `background_color` | string \| null | não | `null` |  |  |
| `padding` | integer \| null | não | `null` | minimum=`0` |  |
| `radius` | integer \| null | não | `null` | minimum=`0` |  |
| `italic` | boolean \| null | não | `null` |  |  |

## Tts

### TtsEdge
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `provider` | literal `"edge"` | sim | — |  |  |
| `voice` | string | sim | — |  |  |
| `rate` | string \| null | não | `null` |  |  |
| `pitch` | string \| null | não | `null` |  |  |
| `volume` | string \| null | não | `null` |  |  |

### TtsGoogle
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `provider` | literal `"google"` | sim | — |  |  |
| `voice` | string | sim | — |  |  |
| `language_code` | string \| null | não | `null` |  |  |
| `speaking_rate` | number \| null | não | `null` | exclusiveMinimum=`0` |  |
| `pitch` | number \| null | não | `null` |  |  |
| `keep_caps` | array[string] \| null | não | `null` |  |  |

### TtsPolly
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `provider` | literal `"polly"` | sim | — |  |  |
| `voice` | string | sim | — |  |  |
| `engine` | literal `"standard"`, `"neural"`, `"long-form"`, `"generative"` \| null | não | `null` |  |  |

### TtsKokoro
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `provider` | literal `"kokoro"` | sim | — |  |  |
| `voice` | string | sim | — |  |  |
| `speed` | number \| null | não | `null` | exclusiveMinimum=`0` |  |

### TtsLocalFile
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `provider` | literal `"local_file"` | sim | — |  |  |
| `audio_file` | string | sim | — |  |  |

## Publish

### PublishBlock
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `approval` | literal `"required"`, `"auto"` | não | `"required"` |  |  |
| `youtube` | [YoutubeSpec](#youtubespec) \| null | não | `null` |  |  |
| `instagram` | [InstagramSpec](#instagramspec) \| null | não | `null` |  |  |

### YoutubeSpec
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `account_id` | integer \| null | não | `null` |  |  |
| `scheduled_at` | string \| null | não | `null` |  |  |
| `title` | string \| null | não | `null` | minLength=`1`; maxLength=`100` |  |
| `description` | string \| null | não | `null` | maxLength=`5000` |  |
| `tags` | array[string] \| null | não | `null` |  |  |
| `category_id` | string \| null | não | `null` | maxLength=`10` |  |
| `privacy` | literal `"public"`, `"unlisted"`, `"private"` \| null | não | `null` |  |  |
| `made_for_kids` | boolean | não | `false` |  |  |
| `synthetic_media` | boolean | não | `false` |  |  |
| `language` | string \| null | não | `null` | maxLength=`10` |  |
| `playlist_id` | string \| null | não | `null` | maxLength=`64` |  |
| `notify_subscribers` | boolean | não | `true` |  |  |
| `thumbnail` | string \| null | não | `"auto"` |  |  |

### InstagramSpec
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `account_id` | integer \| null | não | `null` |  |  |
| `media_type` | literal `"reels"`, `"image"`, `"carousel"`, `"story"` | sim | — |  |  |
| `caption` | string \| null | não | `null` | maxLength=`2200` |  |
| `scheduled_at` | string \| null | não | `null` |  |  |
| `share_to_feed` | boolean | não | `true` |  |  |
| `cover_offset_ms` | integer \| null | não | `null` | minimum=`0` |  |

## Modelos auxiliares

### AudioSettings

`sfx_volume`: volume dos SFX (cena, ações de motion, counter) sem `volume` explícito. Ausente = 1.0.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `ducking` | [Ducking](#ducking) \| null | não | `null` |  |  |
| `music_crossfade_ms` | integer \| null | não | `null` | minimum=`0` |  |
| `sfx_volume` | number \| null | não | `null` | minimum=`0`; maximum=`1` |  |

### Background
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `audio` | [BackgroundAudio](#backgroundaudio) \| null | não | `null` |  |  |
| `visual` | [BackgroundVisual](#backgroundvisual) \| null | não | `null` |  |  |

### BackgroundAudio
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `type` | literal `"file"`, `"directory"` | sim | — |  |  |
| `source` | string | sim | — |  |  |
| `volume` | number \| null | não | `null` | minimum=`0`; maximum=`1` |  |
| `strategy` | literal `"loop"`, `"playlist"` \| null | não | `null` |  |  |

### BackgroundVisual
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `type` | literal `"color"`, `"image"`, `"video"`, `"directory"`, `"remote_asset"`, `"ai"`, `"parent"`, `"html"` | sim | — |  |  |
| `color` | string \| null | não | `null` |  |  |
| `html` | string \| null | não | `null` |  |  |
| `template` | string \| null | não | `null` |  |  |
| `data` | object \| null | não | `null` |  |  |
| `animated` | boolean \| null | não | `null` |  |  |
| `sync` | object \| null | não | `null` |  |  |
| `fps` | integer \| null | não | `null` | minimum=`1`; maximum=`60` |  |
| `source` | string \| null | não | `null` |  |  |
| `slug` | string \| null | não | `null` |  |  |
| `prompt` | string \| null | não | `null` |  |  |
| `content_type` | literal `"image"`, `"video"` \| null | não | `null` |  |  |
| `provider` | string \| null | não | `null` |  |  |
| `params` | object \| null | não | `null` |  |  |
| `fill` | [Fill](#fill) \| null | não | `null` |  |  |
| `scene` | integer \| null | não | `null` | minimum=`1` |  |
| `asset` | literal `"background"`, `"element"` \| null | não | `null` |  |  |
| `index` | integer \| null | não | `null` | minimum=`0` |  |
| `at` | number \| null | não | `null` | minimum=`0` |  |
| `focus` | literal `"center"`, `"face"` \| null | não | `null` |  |  |

### Chapter
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `title` | string | sim | — |  |  |
| `settings` | [Settings](#settings) \| null | não | `null` |  |  |
| `scenes` | array[[Scene](#scene)] | sim | — | minItems=`1` |  |

### Compressor
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `threshold_db` | number \| null | não | `null` | minimum=`-60`; maximum=`0` |  |
| `ratio` | number \| null | não | `null` | minimum=`1`; maximum=`20` |  |
| `attack_ms` | number \| null | não | `null` | exclusiveMinimum=`0` |  |
| `release_ms` | number \| null | não | `null` | exclusiveMinimum=`0` |  |
| `makeup_db` | number \| null | não | `null` | minimum=`0`; maximum=`24` |  |

### CounterFormat
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `prefix` | string \| null | não | `null` |  |  |
| `suffix` | string \| null | não | `null` |  |  |
| `decimals` | integer \| null | não | `null` | minimum=`0`; maximum=`6` |  |
| `decimal` | string \| null | não | `null` |  |  |
| `thousands` | string \| null | não | `null` |  |  |

### CounterSfx
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `source` | string | sim | — |  |  |
| `on` | literal `"start"`, `"each"` | não | `"start"` |  |  |
| `volume` | number \| null | não | `null` | minimum=`0`; maximum=`1` |  |

### Ducking
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `enabled` | boolean \| null | não | `null` |  |  |
| `amount_db` | number \| null | não | `null` | minimum=`0`; maximum=`40` |  |
| `attack_ms` | integer \| null | não | `null` | minimum=`0` |  |
| `release_ms` | integer \| null | não | `null` | minimum=`0` |  |
| `merge_gap_ms` | integer \| null | não | `null` | minimum=`0` |  |

### Fill

Plano de preenchimento de `directory` visual (fundo e elemento).

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `strategy` | literal `"prefer_single"`, `"concat"`, `"single"` \| null | não | `null` |  |  |
| `no_repeat_window` | integer \| null | não | `null` | minimum=`0` |  |
| `image_duration_ms` | integer \| null | não | `null` | exclusiveMinimum=`0` |  |
| `max_clips` | integer \| null | não | `null` | exclusiveMinimum=`0` |  |

### GlobalPlacement
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `safe_area` | [SafeArea](#safearea) \| null | não | `null` |  |  |

### NarrationFx

Pós-processamento da narração (só vídeo). `null` em qualquer camada desliga.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `silence_removal` | [SilenceRemoval](#silenceremoval) \| null | não | `null` |  |  |
| `voice_fx` | [VoiceFx](#voicefx) \| null | não | `null` |  |  |

### PercentStyle

Porcentagem do `progress_bar`; campos omitidos são completados no prepare.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `font` | string \| null | não | `null` |  |  |
| `font_size` | integer \| null | não | `null` | exclusiveMinimum=`0` |  |
| `color` | string \| null | não | `null` |  |  |
| `position` | literal `"right"`, `"left"`, `"above"`, `"inside"` \| null | não | `null` |  |  |
| `gap` | integer \| null | não | `null` | minimum=`0`; maximum=`200` |  |

### SafeArea
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `top` | integer \| null | não | `null` | minimum=`0` |  |
| `bottom` | integer \| null | não | `null` | minimum=`0` |  |
| `side` | integer \| null | não | `null` | minimum=`0` |  |

### Sfx
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `type` | literal `"file"`, `"directory"` | sim | — |  |  |
| `source` | string | sim | — |  |  |
| `volume` | number \| null | não | `null` | minimum=`0`; maximum=`1` |  |
| `at` | [SfxAt](#sfxat) | sim | — |  |  |
| `offset_ms` | integer | não | `0` |  |  |

### SfxAt

Momento do SFX: exatamente um entre `ms`, `word_index` e `transition`.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `ms` | integer \| null | não | `null` | minimum=`0` |  |
| `word_index` | integer \| null | não | `null` | minimum=`0` |  |
| `transition` | literal `"in"`, `"out"` \| null | não | `null` |  |  |

### SilenceRemoval
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `preset` | literal `"tight"`, `"normal"`, `"relaxed"` \| null | não | `null` |  |  |
| `threshold_db` | number \| null | não | `null` | minimum=`-90`; maximum=`0` |  |
| `min_silence_ms` | integer \| null | não | `null` | minimum=`100` |  |
| `keep_silence_ms` | integer \| null | não | `null` | minimum=`0` |  |

### Subtitle
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `enabled` | boolean \| null | não | `null` |  |  |
| `font` | string \| null | não | `null` |  |  |
| `font_size` | integer \| null | não | `null` | exclusiveMinimum=`0` |  |
| `color` | string \| null | não | `null` |  |  |
| `highlight_color` | string \| null | não | `null` |  |  |
| `stroke_color` | string \| null | não | `null` |  |  |
| `stroke_width` | integer \| null | não | `null` | minimum=`0` |  |
| `style` | literal `"classic"`, `"karaoke"` \| null | não | `null` |  |  |
| `max_words` | integer \| null | não | `null` | minimum=`1`; maximum=`12` |  |
| `placement` | [SubtitlePlacement](#subtitleplacement) \| null | não | `null` |  |  |
| `shadow` | [SubtitleShadow](#subtitleshadow) \| null | não | `null` |  |  |
| `italic` | boolean \| null | não | `null` |  |  |

### SubtitlePlacement
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `anchor` | array[any] \| null | não | `null` | minItems=`2`; maxItems=`2` |  |
| `region` | string \| integer \| null | não | `null` | pattern=`^(100(\.0+)?\|[1-9]?[0-9](\.[0-9]+)?)%$`; exclusiveMinimum=`0` |  |

### SubtitleShadow

Sombra da legenda. Campos parciais são mesclados com o que vem de cima; `shadow: null` remove.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `color` | string \| null | não | `null` |  |  |
| `opacity` | number \| null | não | `null` | minimum=`0`; maximum=`1` |  |
| `blur` | integer \| null | não | `null` | minimum=`0` |  |
| `offset` | array[any] \| null | não | `null` | minItems=`2`; maxItems=`2` |  |

### TextRevealShadow
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `color` | string | não | `"#00000080"` |  |  |
| `blur` | integer | não | `6` | minimum=`0`; maximum=`50` |  |
| `dx` | integer | não | `0` |  |  |
| `dy` | integer | não | `4` |  |  |

### Thumbnail

Thumb criada junto com o vídeo: conteúdo `image` filho, de 1 cena.

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `output` | [Output](#output) \| null | não | `null` |  |  |
| `settings` | [Settings](#settings) \| null | não | `null` |  |  |
| `scenes` | array[[Scene](#scene)] | sim | — | minItems=`1`; maxItems=`1` |  |

### VisualPlacement
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `anchor` | array[any] \| null | não | `null` | minItems=`2`; maxItems=`2` |  |
| `width` | string \| integer \| null | não | `null` | pattern=`^(100(\.0+)?\|[1-9]?[0-9](\.[0-9]+)?)%$`; exclusiveMinimum=`0` |  |

### VoiceFx
| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `pitch_shift` | number \| null | não | `null` | minimum=`0.5`; maximum=`2.0` |  |
| `compressor` | number \| [Compressor](#compressor) \| null | não | `null` | minimum=`1`; maximum=`20` |  |
| `layers` | array[[VoiceLayer](#voicelayer)] \| null | não | `null` | maxItems=`4` |  |

### VoiceLayer

Cópia da narração (já cortada) mixada à principal. `gain` obrigatório (>0..2.0).

| campo | tipo | obrigatório | default | limites | descrição |
|---|---|---|---|---|---|
| `pitch_shift` | number | não | `1.0` | minimum=`0.5`; maximum=`2.0` |  |
| `gain` | number | sim | — | maximum=`2.0`; exclusiveMinimum=`0` |  |

## Catálogos

- `TRANSITION_TYPES`: `fade`, `fadeblack`, `fadewhite`, `dissolve`, `wipeleft`, `wiperight`, `slideleft`, `slideright`, `slideup`, `slidedown`, `circleopen`, `smoothleft`, `hblur`, `whip_up`, `whip_down`, `whip_left`, `whip_right`, `zoom_in_through`, `zoom_out`, `diagonal`
- `TRANSITION_EDGE_TYPES`: `fade`, `fadeblack`, `fadewhite`, `dissolve`, `wipeleft`, `wiperight`, `slideleft`, `slideright`, `slideup`, `slidedown`, `circleopen`, `smoothleft`, `hblur`
- `TRANSITION_CAMERA_TYPES`: `whip_up`, `whip_down`, `whip_left`, `whip_right`, `zoom_in_through`, `zoom_out`, `diagonal`
- `EASINGS`: `linear`, `in_sine`, `out_sine`, `in_out_sine`, `in_quad`, `out_quad`, `in_out_quad`, `in_cubic`, `out_cubic`, `in_out_cubic`, `in_quart`, `out_quart`, `in_out_quart`, `in_expo`, `out_expo`, `in_out_expo`, `in_back`, `out_back`, `in_out_back`, `out_elastic`, `out_bounce`
- `SCENE_MOTION_TYPES`: `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `pan_up`, `pan_down`
- `MOTION_PROPS`: `x`, `y`, `scale`, `zoom`, `rotation`, `opacity`, `blur`, `reveal_x`, `reveal_y`
- `REVEAL_PROPS`: `reveal_x`, `reveal_y`
- `REVEAL_MAX`: `1.2`
- `BACKGROUND_MOTION_PROPS`: `zoom`, `x`, `y`, `rotation`
- `MOTION_BASE`: `{"blur": 0, "opacity": 1, "reveal_x": 1, "reveal_y": 1, "rotation": 0, "scale": 1, "x": 0, "y": 0, "zoom": 1}`
- `MOTION_MAX_KEYS`: `24`
- `STUDIO_FPS`: `{"high": 30, "low": 30, "medium": 30}`
- `AI_IMAGE_PROVIDERS`: `pollinations`, `gemini`, `modelscope`
- `AI_VIDEO_PROVIDERS`: `pollinations`, `gemini`
- `FOCUS_TYPES`: `ai`, `directory`, `image`, `remote_asset`, `video`
- `TEXT_REVEAL_MAX_UNITS`: `400`
- `VOICE_LAYERS_MAX`: `4`
