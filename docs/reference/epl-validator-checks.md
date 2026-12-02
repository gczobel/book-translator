# ePLMulti ePLValidator: catalogue of checks (static read, nothing executed)

Sources: utils/ePLCombi/ePub3/ePLValidator/{validar.py,constantes.py,auxiliares.py} and utils/ePLCombi/ePub2/ePLValidator/ (same files).
Counts: ePub3 = 121 errors (listaerrores 1-121) + 17 warnings; ePub2 = ~140 errors (numbering has gaps, up to 153) + ~35 warnings.
Severity: val_e = error, val_w = warning, val_i = info/autofix. Messages are in Spanish.

## KEY FINDING
The validator checks the ePubLibre BASE TEMPLATE conformance, not prose typography. It has NO check for:
- "..." vs the ellipsis character
- stray period after "...?"
- missing period after a closing guillemet before a narrative tag
- raya (—) vs «» dialogue style, or mixed dialogue layout
- straight vs curly quotes, double spaces in body text
The only body-text typography it touches is below (section "Typography"). Dialogue style is never validated: the only hits for « and — are inside the FR-only nbsp warning regex and the 'malaraya' dash check. The spec for dialogue lives in the ePL style manual, not in this code.

Most checks compare fixed pages (cubierta, sinopsis, titulo, info, dedicatoria, epigrafe, autor, notas, nav/TOC) line by line against the plugin's epub_base/Text/*.xhtml. They only make sense for books built from the ePL base, so most are not applicable to our export.

## 1. Metadata (OPF)
ePub3 codes (ePub2 code in brackets where it differs):
- E1 [E2/E3/E4] Missing (ePub2 also empty / repeated) metadata fields: title, creator, language, description, etc.
- E2 [E6] Language not in accepted list. Accepted: es ca de en eo eu fr gl it pt sv zh. Machine-checkable. We pass for 'es'.
- E110 [E3] dc:description (sinopsis) empty. `<dc:description>(.+?)</dc:description>`. Machine-checkable.
- W17 [W11] sinopsis.xhtml text differs from dc:description (tags stripped via auxiliares.quita_etiquetas: i/em/cite -> « », sup notes removed, whitespace normalised).
- E3-E6 [E9-E13] BookId: must not equal the base uuid (urn:uuid:125147a0-df57-4660-b1bc-cd5ad2eb2617 or all zeros), not empty, format `\w{8}-\w{4}-\w{4}-\w{4}-\w{12}`, and equal to NCX `dtb:uid`. Machine-checkable (UUID format and OPF/NCX match).
- E9-E14 [E17-E24] Genre/subgenre: genre and subgenre present, from the approved lists (Ficción genres: Cómic Guion Novela Poesía Publicaciones periódicas Relato Teatro; subgenres incl. Aventuras, Ciencia ficción, Fantástico, Histórico, Intriga, Juvenil, Romántico, Terror...), no repeats, no mixing ficción/no ficción. These are dc:subject values. Machine-checkable against the list.
- E15-E17 [E25-E27] Title: not the base title; found in titulo.xhtml (`<h1 class="ttitulo" epub:type="title">`); equals the metadata title.
- E18-E26 [E28-E36] Author: not the base author; present; file-as ("Ordenar como", "Apellido, Nombre") present and consistent; ePub2 E36 file-as must contain a comma; E37 multiple authors written "AA. VV.".
- E23-E24 translator in metadata vs info page (`<p>Traducción: ...</p>`). Roles: role codes trl, edt, ill, cov, dsr, etc.; E105 "Diseñador" is not a colaborador for cover design; E108 collaborator with role missing from info.xhtml.
- E33-E38 series/saga/volume (metadata calibre:series / series_index vs `<p class="tserie">` in titulo.xhtml).
- E39-E43 revision number ("ePub rN.M", `<p class="trevision">ePub r(.+)</p>`) vs file name and metadata.
- E44-E50, E114/E115 dates: original publication date not base, not later than current year, matches info page; modification date (dcterms:modified) matches titulo `tfirma/tfecha`; BCE years need "a. C.".
- E51-E52 editor alias consistent between titulo and info.
- E105-E107 misc roles, "Título original" present in info (W13 warning).
- E111 (ePub3) `<meta property="ibooks:specified-fonts">true</meta>` required with fonts.
- W10/W11 [W37/W38] accessibility metadata (`schema:*` meta, e.g. accessMode, accessibilityFeature) missing or wrong. Machine-checkable.
- ePub2: E5 description equals base; E7 publisher must be exactly "ePubLibre"; E93-E95 forbidden/incomplete/unnecessary OPF entries (`name="calibre:(?!series)`, `<dc:source>`, empty attrs `<\S+ \S+="">`, `opf:event="creation"` date); E1 broken OPF.
Not applicable to us: anything tied to ePL base, file-name conventions, alias, revision, editor. Applicable: language, description, BookId format/uniqueness, title, author, file-as, cover meta, a.C.

## 2. File names and structure
- E53-E60 [E66-E72] ePL file name format `Author - [Series nn] Title [ePL-ID] (rN.M) [lang].epub`; allowed chars `ascii_letters+digits+' _-[]().,&'`; ePL-ID required; `[ES]` unnecessary. NOT applicable (our file naming differs).
- E61 [E75] First four fixed sections must be in order `['cubierta.xhtml','sinopsis.xhtml','titulo.xhtml','info.xhtml']` (spine order). E62 [E76] autor.xhtml must come before notas*.xhtml (`notas.*\.xhtml`, `autor\.xhtml`). This is the section order portada, sinopsis, título, info, then dedicatoria/epígrafe, text, autor, notas, nav.
- E67 [E80] concept 'Portada' (guide/landmark) for cubierta.xhtml; E63-E66 cover-image concept, cover.xxx must exist and be marked as cover (`<meta name="cover" content=...>` regex). Machine-checkable.
- E68, E85-E86, E96, E109 fixed pages must equal base template (line by line); E81 [E81] "texto sin modificar" (template placeholder text left in).
- E70, E73, E90, E97-E98 junk/unreferenced files (in zip but not in manifest; file not used by any xhtml). Machine-checkable.
- E88 toc.ncx must exist; E89 `<guide>` must exist (ePub3 requires both even though EPUB3 uses nav). E91/E92 guide entries untranslated.
- E78/E79 [E122/E123, E144] zip structure: mimetype first, stored, content `application/epub+zip`, no trailing garbage, no duplicate names. Machine-checkable.
- E118/E120 [E118,E149] id with characters outside `[a-zA-Z0-9\-_]`; file name equals another file's id.
- W [23] sections should be .xhtml; W [10] rename Sigil "SectioXXX" files to descriptive names.
- E117 [E114] "text outside a suitable container": text directly in body/div not in p/li/blockquote etc. Machine-checkable.
- E118 empty tags `(<div>)`; E119 empty paragraphs `<p\s*(/>|></p>)` (ePub3 lists empty `<p>` as error). Machine-checkable. Relevant if our exporter writes empty p.
- ePub2 E83/E84 heading hierarchy must start at `<h1>`; E105/E106 non-consecutive headings prevent TOC check.
- ePub2 E124/E125 stylesheet must be first `<link>` and present in each section.
- E126/E127 [E126/E127 ePub2 warns] each xhtml needs `lang`/`xml:lang` and `<title>`. E103/E104 `xml:lang` without `lang` and vice versa (ePub3); E60 head language vs metadata language. Regex `<html[^>]+.*lang="([\w-]+)".*xml:lang="([\w-]+)">`. Machine-checkable and cheap.

## 3. CSS and classes
- E7/E8 [E14/E16] `epl.css` must exist and equal base epl_new.css or epl_old.css (line by line). NOT applicable.
- E71 [E100] class/id used in xhtml but not defined in CSS; E72 [E101] rule defined but not used. Machine-checkable as an own-CSS consistency check.
- E77 [E121] style does not have the glyph for a character (embedded font coverage). E75/E85/E100-E102 [E108-E116] embedded font declared/used/approved/with file; W12 font-family not defined as embedded font.
- E99 attribute selector without namespace. E106 [E124/125] stylesheet applied. E121 [E151] empty `@media`/`@supports` `(@media.*|@supports.*){\W*}`.
- ePub2 warnings: don't combine >2 styles, no margin+padding together, no scalable lateral margins, one definition per line, `class="calibre|mso"` classes error (E120, `(?i) (class="[^"]*\b(calibre|mso)[^"]*")`), no inline `style="..."` (`(style="[^"]+")`), no `title` duplicating heading, `type` attr other than text/css.
- ePub2 E103 extra space in class application; E88... see notes.

## 4. Typography and punctuation (the whole list; very thin)
- W14 [W25] "Possible duplicated paragraph": `((<p(?!>(?:&nbsp;|&#160;)</p>).+?/p>)\s*\2)` (two identical consecutive `<p>`). Warning. Machine-checkable.
- W15 [W26] "This X looks like a multiplication sign": `(?i)(\d(\s|(?:&nbsp;|&#160;))*x(?=(\s|(?:&nbsp;|&#160;))*\d))`. Warning.
- W16 [W16] "Possible unnecessary nosep/nbsp": a nbsp or `nosep` span inside `p|li|dt|dd` whose preceding text is under 20 chars. The accepted exceptions pattern is French-only (`«|—|\w{1,3}\.` + nbsp, nbsp before `»?!:;`). For Spanish (idioma != FR) any nbsp in a short paragraph is warned. Relevant: nbsp after « or before » would be flagged for 'es' if the paragraph is short.
- ePub2 E90 "Wrong character instead of raya": `([‐-‒―‾─━])` (hyphen U+2010, non-breaking hyphen U+2011, figure dash U+2012, horizontal bar U+2015 and box-drawing). So only U+2014 (—) is accepted as a dash. Machine-checkable.
- ePub2 E91 "Wrong or combining character": `([\u0080-\u009F᪰-᫿᷀-᷿ - ‌-‏⃐-⃿︠-︯])` (C1 controls, combining marks, special spaces U+2000-200A, ZWNJ/ZWJ/LRM/RLM). Machine-checkable.
- ePub2 W28 IPA extensions `[ɐ-ͯ]`; ePub2 entity blacklist E120 (`&emsp;|&#8193;|&ensp;|&#65279;|&#8213;|&#8210;|&#8209;|&lrm;|&rlm;|&oline;|&crarr;|&sdot;|&lowast;|&prime;|&Prime;|...`).
- ePub2 REPLACEMENTS in ePub3 (line 978): `&nbsp;` -> `&#160;`, `&thinsp;` -> `&#8201;` (autofix when 'modificar').
- ePub2 E82 "Unnecessary punctuation at end of line" ONLY on titulo.xhtml and info.xhtml `<p>`: `((?<!\b(Lic|Mag|MBA|PhD|SRL))(?<!\b([DJS]r|M[DdGg]|[A-ZÀ-Þ][A-ZÀ-Þ]))(?<!\b[A-ZÀ-Þc])\.|,|(?<!<p>(?:&nbsp|&#160));|:)(</\w+>|)</p>`. Not body text.
- ePub2 `="( |&nbsp;|&#xA0;|&#160;|&#8203;|&shy;)` leading/trailing space inside attribute values.
- Nothing for: ellipsis, `...?`, `».`, dialogue, quotes, double spaces, numbers/thousand separators, `¿¡` pairing.

## 5. Notes / footnotes
ePub3 notes (notas.xhtml): call `<sup.*?><a href="(.xhtml)#(.*?)" id="(.*?)" epub:type="noteref" role="doc-noteref">\[(.*?)\]</a></sup>`; note `<div class="nota" id=".." epub:type="footnote" role="doc-footnote">` with backlink `<a href=".." role="doc-backlink">\[(.{1,7})\]</a>`; body `<body epub:type="backmatter footnotes" ...>`.
- E69 non-standard note code; E74 note call without target; E76 note target without call; E94 notas file has no notes in the right format; E98 old-format links (`<p(?:><a|) id="..."><sup>...<a href=...>&lt;&lt;</a></p>`).
- ePub2: E88 sub-checks: missing brackets in `<sup>`, no space after number, return link `&lt;&lt;` must be at end of note, empty anchor, call without `<sup>`, `<sup>` with spare spaces; "Nota huérfana / Llamada huérfana" (call and note must point to each other, both directions). Machine-checkable if we emit footnotes.
- E111 (ePub2) link without target.

## 6. Images
- E27 cover size between 600x900 and 1600x2400 px (ePub2 E40: 600x900 to 1200x1800), E28 ratio h/w = 1.50 (2:3). Machine-checkable.
- E29/E41 image cannot be processed; E30-E32 cubierta.xhtml svg viewBox and width/height must match the cover image: `<svg viewBox="0 0 (\d+) (\d+)".+width="(\d+)" height="(\d+)"/></svg>`.
- E86 [E152] image in manifest but not used; E87 [E153] used but not in manifest; E116 [E43] image coincides with base template image; ePub2 E45/E46 width max 600, height recommended max 400 px (inline images), E48 progressive JPEG not allowed.
- W4/W17 image with embedded metadata (EXIF/XMP, via exiv2/exiftool). W9 [E128 commented out] images need alt description. E126-ish `alt=""` rule: `\s(?!alt\b)(\b\w+="\s*")` flags empty attributes other than alt.
- E82/E83 (ePub3) icon fuente.png/enlaces.png in info.xhtml when fonts/external links exist; ePub2 W13 external links discouraged `<a[^>]*?href="http(s|):`.

## 7. TOC / nav
- E88 toc.ncx required; E89 guide required; ePub3 nav.xhtml checked against base: `<nav epub:type="toc" id="toc" role="doc-toc"><h1>.+?</h1>`; body `<body epub:type="frontmatter">` or `"backmatter"` depending on nav position; E6 [E13] BookId OPF vs NCX; E80 [E133] "BookID corrected, regenerate TOC"; ePub2 E8 "TOC appears not regenerated recently", E102 TOC auto-regenerated, E83 heading following titulo must be h1.
- E91/E92 guide concept names untranslated (e.g. 'cover' -> 'Portada', 'copyright-page' -> 'Créditos' ...) via the `traducconcepto` dictionary (es: Portada, Agradecimientos, Dedicatoria, Epígrafe, Prólogo, Glosario...). Machine-checkable for our es EPUB.

## Machine-checkable on our export without ePL base
OPF: language, description non-empty, UUID BookId and uniqueness, dc:title/creator, file-as with comma, cover meta and cover image 600x900..1600x2400 ratio 1.5, genre list (optional). Structure: mimetype/zip layout, junk files, unreferenced images/manifest mismatches, toc.ncx + guide, spine order (cubierta, sinopsis, titulo, info), lang+xml:lang and `<title>` in each xhtml, empty `<p>`/`<div>`, text outside containers, CSS class defined/used consistency, duplicate consecutive paragraphs, forbidden dash characters (U+2010-2015 except 2014), combining/special-space chars, `&nbsp;` misuse, footnote call/backlink pairing, `\d x \d`.
Needs human or ePL base: file name rules, epl.css equality, fixed pages equal to base, alias, revision, editor names, fonts approval, accessibility metadata choice.

## Relevance to our known issues
- "..." instead of "…": NOT checked. We must own this check.
- Stray period after "…?": NOT checked (only titulo/info trailing punctuation E82 in ePub2).
- Missing period after closing » before a narrative tag: NOT checked.
- Mixed dialogue layout (116 paragraphs with — vs 104 with «): NOT checked; ePL code accepts both and never inspects dialogue. Only dash codepoint (E90) is checked and U+2014 is the accepted raya. The French-only nbsp exceptions list shows « and — as spacing signs, nothing more.
- Closest useful ePL checks for us: E90 (wrong dash chars), E91 (special space/combining chars), W14 duplicate paragraph, W15 "x" between digits, W16 nbsp, E117/E119 empty/text outside container, notes pairing, cover size/ratio, lang/title in head, toc.ncx+guide.

## License and network/shell risk
- licenses/ePLMulti.txt: Proyecto Scriptorium; GNU GPL v3 or later, but only "siempre que no se haga con ánimo de lucro y se cite a los autores" (non-profit restriction and attribution; this extra clause is not standard GPL, so reusing code in a project that is not clearly non-profit is risky). File is Latin-1 encoded. Re-implementing the regexes from scratch from this catalogue is safer than copying code.
- Phone-home / downloads (outside the validator itself): utils/update.py downloads https://www.dropbox.com/s/mymm27bmvlgu729/ePLMulti.zip?dl=1 and extracts over the plugin folder (self-update, code replacement); utils/W_main.py fetches version.xml and ListaFuentes.html from Dropbox; utils/ePLActualizaciones/{EPUBCheck,CSSValidator}/actualizar.py and ePLSubsetFonts/SubsetFonts.py query api.github.com and probe `socket.create_connection(('8.8.8.8', 53))`; utils/ePLFuentes/fuentes.py downloads fonts.
- Shell/subprocess: utils/funciones.py runs exiv2/exiftool; utils/ePLCombi/plugin.py runs `java -version` (EPUBCheck); FlightCrew plugin Popen; utils/ePLImport/ePub3/importar_ePub2.py uses `os.system('ebook-convert ...')` and `subprocess.run(..., shell=True)` with file names interpolated (injection-prone); ePLTTS runs MergeMP3; utils/h_files.py uses osascript/mdfind (macOS). The ePLValidator files themselves import no network/subprocess modules; they only read files, write temp dir, zip/unzip the book. No obfuscated code seen in the validator; I did not audit the whole tree or bundled binaries.
