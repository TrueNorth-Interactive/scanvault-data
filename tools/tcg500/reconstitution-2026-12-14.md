# Pokemon 100 reconstitution — December 14, 2026 (early rebuild)

Dan's call Dec 14: 43 of 100 excluded was too many. The list was rebuilt
early from TCGplayer's November 2026 best-sellers ($50+ band, copies-sold
rank + average price; copies-sold rank, not GMV). Every addition and
promotion was identity-verified per card on TCGdex (name, number, set)
with a current market price checked against its November average.

## Result
- Counted: 57 -> 96 of 100. Waiting: 43 -> 4 (all no usable TCGplayer
  market price in the TCGdex feed: Mew ex 30th #152, Ancient Mew,
  Mew Crown Zenith Galarian Gallery GG10, Charizard Celebrations
  Classic Collection CC002). They join automatically the day they price.
- Index continuity: new/promoted cards seed a single Dec 14 close and
  contribute from Dec 15; Dec 14's step (-0.04%, 1001.3) is only the
  previously counted 57 cards at today's prices. No jump from the swap.
- 8 gap-pool placeholders were PROMOTED, not replaced: they are in the
  November $50+ best-sellers with real evidence (Morpeko ex #14,
  Mega Darkrai ex #120 #17, Zapdos ex #18, Venusaur ex #20,
  Blastoise ex #28, Gardevoir ex #38, Mega Charizard X ex #130 #43,
  Greninja ex #100). Replacing them with lower-ranked cards would have
  been less honest than promoting them.
- Builder bug found and fixed: cards whose variants_detailed entries
  carry no pricing block but whose top-level pricing does (Gardevoir ex,
  Jessie & James, M Charizard EX xy12-101, M Rayquaza EX xy6-76) read
  as priceless. The XY megas price at ~$103/$104 and now count.
- Art: 22 of 31 additions return HTTP 200 on the TCGdex CDN; 9 are 404
  (151 / Ascended Heroes / White Flare / Galarian Gallery sets the CDN
  lacks) and rely on the app's art fallback chain, same as existing
  constituents. Identity was verified independently of art.
- Base Set additions seed at TCGplayer market price (condition-mixed,
  e.g. Charizard $991.32 vs November average sale $357 across
  conditions); daily % moves from the seed are unaffected.

## Added (31)
- Charizard (xy12-11) — Evolutions #11
- Meowth ex (me3-121) — Perfect Order #121
- Pikachu (sv3pt5-173) — 151 #173
- Mew (swsh12.5gg-GG10) — Crown Zenith Galarian Gallery #GG10
- Bulbasaur (sv3pt5-166) — 151 #166
- Charmeleon (sv3pt5-169) — 151 #169
- Squirtle (sv3pt5-170) — 151 #170
- Steven's Metagross ex (me2pt5-289) — Ascended Heroes #289
- Charmander (sv3pt5-168) — 151 #168
- Lillie's Clefairy ex (sv9-184) — Journey Together #184
- Team Rocket's Moltres ex (sv10-229) — Destined Rivals #229
- Mega Kangaskhan ex (me1-182) — Mega Evolution #182
- Charizard (cel25cc-CC002) — Celebrations Classic Collection #CC002
- Venusaur (base1-15) — Base Set #15
- Blastoise (base1-2) — Base Set #2
- Bulbasaur (sv7-143) — Stellar Crown #143
- Squirtle (sv7-148) — Stellar Crown #148
- Mega Latias ex (me1-181) — Mega Evolution #181
- Eevee (sv6-188) — Twilight Masquerade #188
- Charizard (base1-4) — Base Set #4
- Gastly (sv5-177) — Temporal Forces #177
- Milotic ex (sv8-237) — Surging Sparks #237
- Mega Dragonite ex (me2pt5-295) — Ascended Heroes #295
- Jessie & James (sm115-68) — Hidden Fates #68
- Maushold (sv2-226) — Paldea Evolved #226
- Celebi V (swsh8-245) — Fusion Strike #245
- Groudon (sv4-199) — Paradox Rift #199
- Oshawott (sv10.5w-105) — White Flare #105
- Tyranitar (sv2-222) — Paldea Evolved #222
- Raichu (sv2-211) — Paldea Evolved #211
- Pikachu ex (sv8-247) — Surging Sparks #247

## Promoted from gap pool (8)
- Mega Charizard X ex (me2-130) — Phantasmal Flames #130
- Morpeko ex (me5-117) — Pitch Black #117
- Mega Darkrai ex (me5-120) — Pitch Black #120
- Gardevoir ex (sv1-245) — Scarlet & Violet #245
- Venusaur ex (sv3pt5-198) — Scarlet & Violet—151 #198
- Blastoise ex (sv3pt5-200) — Scarlet & Violet—151 #200
- Zapdos ex (sv3pt5-202) — Scarlet & Violet—151 #202
- Greninja ex (sv6-214) — Twilight Masquerade #214

## Dropped: gap-pool, no November evidence (16)
- Mew (me55-R) — 30th Celebration #R
- Mew (me55-B) — 30th Celebration #B
- Mew (me55-G) — 30th Celebration #G
- Charizard ex (sv4pt5-234) — Paldean Fates #234
- Alakazam ex (sv3pt5-201) — Scarlet & Violet—151 #201
- Iron Crown ex (sv5-206) — Temporal Forces #206
- Mew ex (me55-158) — 30th Celebration #158
- Jirachi ex (me55-155) — 30th Celebration #155
- Sylveon ex (me55-153) — 30th Celebration #153
- Mewtwo ex (me55-157) — 30th Celebration #157
- Pikachu ex (me55-149) — 30th Celebration #149
- Gengar ex (me55-154) — 30th Celebration #154
- Mewtwo ex (me55-151) — 30th Celebration #151
- Salamence ex (me55-156) — 30th Celebration #156
- Greninja ex (me55-148) — 30th Celebration #148
- Fuecoco ex (me55-147) — 30th Celebration #147

## Dropped: under $5 floor (15)
- Mega Gengar ex (me2-56) — Phantasmal Flames #56
- Chien-Pao ex (svp-30) — Scarlet & Violet Black Star Promos #30
- Slowpoke (me5-29) — Pitch Black #29
- Meowth ex (me3-62) — Perfect Order #62
- Mega Excadrill ex (me5-65) — Pitch Black #65
- Beedrill ex (me4-3) — Chaos Rising #3
- Poke Pad (me3-81) — Perfect Order #81
- Lillie's Determination (me1-119) — Mega Evolution #119
- Special Red Card (me4-82) — Chaos Rising #82
- Fomantis (me5-85) — Pitch Black #85
- Pikachu (me55-40) — 30th Celebration #040
- Mew ex (me55-66) — 30th Celebration #066
- Gengar ex (me55-90) — 30th Celebration #090
- Talonflame ex (me6-88) — Delta Reign #088
- Mega Rayquaza ex (me6-84) — Delta Reign #084
