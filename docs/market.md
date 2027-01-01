# Market-research companion (`printguard market`)

An optional, fully offline companion to the PDF checker. It helps plan
*what* to publish and *when*, while `printguard check` verifies the file.

**Honesty rules**

- No scraping, no network calls, no Amazon API.
- PrintGuard has **no** Amazon sales, rank, or search-volume data and
  invents none. Scores combine only numbers **you** researched manually,
  with the formula printed next to the result.
- Spanish seed phrases are starting examples to verify yourself in
  Amazon autocomplete — they are not demand data.
- Rules attributed to KDP below were verified **2027-01-01** against
  KDP's official help pages (sources at the end). KDP changes its
  rules; re-check before relying on them. Anything not sourced there
  is a labeled estimate/heuristic, not an Amazon rule.

## Marketplaces

```bash
printguard market markets
```

Lists **17 KDP storefronts** with domain, main language, currency, and
format support. The Kindle eBook and paperback storefront sets are
**different** (verified 2027-01-01):

- **eBook (13):** US, UK, DE, FR, ES, IT, NL, JP, BR, CA, MX, AU, IN.
- **Paperback (14):** US, CA, UK, DE, ES, FR, IT, NL, IE, BE, PL, SE,
  AU, JP. KDP states `amazon.com.br`, `amazon.com.in`, and
  `amazon.com.mx` do **not** support paperback/hardcover distribution,
  while IE/BE/PL/SE are paperback stores without a Kindle store in
  this list.

Spanish is two different markets: Spain (`amazon.es`, EUR, eBook +
paperback) and Mexico (`amazon.com.mx`, MXN, eBook only), plus
Spanish-language shoppers on `amazon.com`. Vocabulary differs
(ordenador/computadora, coche/carro, zumo/jugo, gafas/lentes,
móvil/celular) — check seeds in each storefront.

## Occasion calendar

```bash
printguard market calendar --market ES --year 2027
printguard market calendar --market MX --year 2027 --lead-days 75
printguard market calendar --market US --year 2027 --format json
```

Fixed and movable public dates per market: Valentine's Day (Brazil:
Dia dos Namorados, 12 June), Mother's/Father's Day variants (Spain:
first Sunday of May / 19 March; Mexico: 10 May fixed; UK/IE Mothering
Sunday, Easter − 21 days; Germany: Ascension Day; France: last Sunday
of May, moved to the first Sunday of June when that Sunday is
Pentecost; Belgium: second Sundays of May/June; Poland: 26 May /
23 June fixed; Sweden: last Sunday of May / second Sunday of
November; Australia: Father's Day in September), Easter (computed),
Halloween, Día de Muertos (MX), Día de Reyes (6 January, ES/MX),
Día del Libro / Sant Jordi (23 April, ES — also UNESCO World Book and
Copyright Day), back-to-school windows (April in Japan, January in
Brazil/Australia, late summer in Europe/US), Sinterklaas (NL),
St Nicholas (DE), Thanksgiving (US/CA), Black Friday window,
Christmas, national days, summer-vacation and graduation windows.

Date sanity was spot-checked 2027-01-01 (Día de Reyes 6 Jan, Día del
Libro 23 Apr, ES/MX/FR/UK Mother's and Father's variants; sources
below). The calendar is a planning aid, not an exhaustive holiday
list: back-to-school/summer/Black-Friday windows and the
**publish-by range 60–90 days before** each occasion (or a single
date with `--lead-days`) are **estimates/heuristic lead times**, not
Amazon rules — seasonal books need time to be indexed, reviewed, and
discovered before shoppers arrive.

Lunar observances (Ramadan/Eid, Diwali, Hanukkah) move every year and
are **not** computed — check them manually for the year you plan.

## Keyword validation

```bash
printguard market keywords --title "Dinosaur Coloring Book for Kids" \
  "activity book ages 4-8" "preschool workbook tracing" ...
printguard market keywords --lang es --title "Libro para colorear" \
  "actividades para niños" ...
```

Checks your backend phrases against KDP's published guidance
(verified 2027-01-01): **up to seven keywords or short phrases**;
KDP tells you to watch the character limit in the text field but does
not publish the number on its help page — **~50 characters per slot
is the commonly reported form limit, so the counter in the KDP form
is authoritative**. Avoid information already in your metadata
(title, contributors) or categories, subjective claims about quality
("best novel ever"), time-sensitive statements ("new", "on sale"),
Amazon program names ("Kindle+", formerly Kindle Unlimited, and
"KDP Select"), quotation marks, and HTML tags; references to sales
rank ("bestselling"), advertisements/promotions ("free"), other
authors/books, and unrelated content are prohibited. The validator's
EN/ES/FR/DE banned-term lists are starter basics derived from those
categories — **not** KDP-published word lists and not exhaustive.
Exit code 1 when an error-level issue is found, 0 otherwise.

## Niche scoring (your numbers, transparent formula)

First research manually in the storefront: count search results, note
average price and review counts of the top books, judge demand and
production difficulty. Then:

```bash
printguard market niche --demand 8 --competition 800 \
  --avg-price 9.99 --avg-reviews 25 \
  --seasonality 9 --difficulty 4 --series 8
```

Weights: demand 30%, competition 25% (log scale: 100 at ≤100 results,
0 at ≥100k), reviews barrier 15% (100 at ≤10 average reviews, 0 at
≥1000), price 10% (heuristic sweet spot 6.99–14.99 in market
currency — an estimate, not an Amazon rule), difficulty 10% (easier
scores higher), seasonality 5% (10 = evergreen), series potential 5%.
The output prints every subscore and warning. It is a decision aid,
not a sales prediction.

## Spanish seed phrases

```bash
printguard market seeds
printguard market seeds --category coloring-kids
```

Categories: `coloring-kids`, `activity-kids`, `coloring-adults`,
`learning`. Type each seed into `amazon.es` and `amazon.com.mx` search
and record autocomplete suggestions yourself; that manual check is the
research — the seeds only save you a blank page.

## Royalty estimate and checklist

```bash
printguard market royalty --price 9.99 --print-cost 3.20
printguard market royalty --price 7.99 --print-cost 3.20 --rate 0.50
printguard market checklist
```

Royalty = **rate × list price − printing cost**. There is no single
"standard" paperback rate (verified 2027-01-01): on Amazon
marketplaces KDP pays **50% at or below** a per-marketplace
list-price threshold and **60% at or above** it — e.g. 9.98/9.99 USD
(amazon.com), 9.98/9.99 EUR (DE/FR/IT/ES/NL/IE/BE), 7.98/7.99 GBP
(UK), 13.98/13.99 CAD (CA), 13.98/13.99 AUD (AU), 999/1000 JPY (JP),
39/40 PLN (PL), 109/110 SEK (SE) — and **40%** for Expanded
Distribution. Pass the rate that applies (`--rate`, default 0.60) and
get the printing cost from KDP's own calculator for your trim, page
count, ink, and marketplace; verify in your dashboard. The checklist
covers title, keywords, up to 3 categories, description, cover
thumbnail, A+ Content, series page, seasonal timing, proof copy, and
per-market pricing.

## Sources (verified 2027-01-01)

KDP official help (rules above; re-check, KDP changes them):

- Paperback Printing Cost — paperback marketplaces; BR/IN/MX do not
  support paperback/hardcover distribution; 50%/60% minimum-price
  basis: https://kdp.amazon.com/help/topic/G201834340
- Groundwood Paper — "all marketplaces where KDP paperbacks are
  supported" (14 stores): https://kdp.amazon.com/en_US/help/topic/G99WKT9FARBGHBJF
- Paperback Royalty — 50%/60% thresholds per marketplace, 40%
  Expanded Distribution: https://kdp.amazon.com/en_US/help/topic/G201834330
- Make Your Book More Discoverable with Keywords — up to seven
  keywords/short phrases, watch the field character limit, avoid
  list: https://kdp.amazon.com/help?topicId=G201298500
- Metadata Guidelines for Books — prohibited keyword references
  (sales rank, promotions, other authors, HTML):
  https://kdp.amazon.com/help/topic/G201097560
- KDP Categories — select 3 categories in title setup:
  https://kdp.amazon.com/en_US/help/topic/G200652170

Occasion-date spot checks:

- UNESCO, World Book and Copyright Day, 23 April:
  https://www.unesco.org/en/days/world-book-and-copyright
- France, Fête des mères rule (last Sunday of May; first Sunday of
  June if Pentecost), Code de l'action sociale et des familles,
  art. D215-2:
  https://www.legifrance.gouv.fr/codes/section_lc/LEGITEXT000006074069/LEGISCTA000006178331/
- Mexico, Día de las Madres 10 May (gob.mx):
  https://www.gob.mx/profedet/articulos/10-de-mayo-dia-de-las-madres-106462
- Día de Reyes (6 Jan, ES/MX), Día del Padre ES/IT (19 Mar), ES
  Mother's Day (first Sunday of May), UK/IE Mothering Sunday, and
  BE/PL/SE variants were cross-checked against public holiday
  references on 2027-01-01; treat non-fixed commercial dates as
  customary, not statutory, unless a source above says otherwise.
