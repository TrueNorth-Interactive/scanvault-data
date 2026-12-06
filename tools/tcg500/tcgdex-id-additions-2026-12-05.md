# TCGdex id additions — December 2026 reconstitution (2026-12-05)

New cards in `tcg500-constituents-2026-12-05.json` that are NOT in the live
`tcg500-constituents.json`. One line per card: name, set, pokemontcg id,
TCGdex id. All TCGdex ids were resolved live against api.tcgdex.net on
2026-12-05; every image URL in the new file was checked with an HTTP
HEAD/GET and returned 200.

**Adoption notes (read before swapping the file in):**
- `mep-108`, `mep-109`, `mep-110`: pokemontcg.io carries NO `mep` set
  (verified: `set.id:mep` returns 0 cards). The constituents `id` values
  are the TCGdex ids. Add all three to `tcg500-tcgdex-ids.json`.
- `miscp-001` (Ancient Mew): pokemontcg.io id NOT verified — the API
  returned 500/502 for the name query during this pass. TCGdex id used.
  Re-verify the pokemontcg id before publishing.
- `me6-*` (Delta Reign): TCGdex set is `me06`. The builder's deterministic
  set-part converter should map `me6` -> `me06`; add to the id-map to be safe.
- `me55c-*` (Classic Collection): TCGdex set is `30th-c` — NOT `ex10`.
  The Nov pass mapped `me55c` to `ex10` (Unseen Forces); that is wrong and
  also made the Scizor ex image point at the wrong card. Correct
  `TDX_SET_SPECIALS` in `build-tcg500-snapshots.py` (`me55c` -> `30th-c`)
  when adopting, and add `me55c-4`, `me55c-149`, `me55c-203` to the id-map.
  The Scizor ex row itself keeps id `me55c-108` (correct pokemontcg number,
  verified live); only its image URL changes to `.../me/30th-c/025`.

## Additions

- Umbreon ex, Mega Evolution Promo, pokemontcg `mep-110`, tcgdex `mep-110`
- Espeon ex, Mega Evolution Promo, pokemontcg `mep-108`, tcgdex `mep-108`
- Pikachu ex, Mega Evolution Promo, pokemontcg `mep-109`, tcgdex `mep-109`
- Lugia, 30th Celebration: Classic Collection, pokemontcg `me55c-149`, tcgdex `30th-c-029`
- Charizard, 30th Celebration: Classic Collection, pokemontcg `me55c-4`, tcgdex `30th-c-001`
- Magikarp, 30th Celebration: Classic Collection, pokemontcg `me55c-203`, tcgdex `30th-c-030`
- Mega Rayquaza ex, Delta Reign, pokemontcg `me6-138`, tcgdex `me06-138`
- Raikou ex, Delta Reign, pokemontcg `me6-136`, tcgdex `me06-136`
- Mega Rayquaza ex, Delta Reign, pokemontcg `me6-141`, tcgdex `me06-141`
- Talonflame ex, Delta Reign, pokemontcg `me6-088`, tcgdex `me06-088`
- Mega Rayquaza ex, Delta Reign, pokemontcg `me6-084`, tcgdex `me06-084`
- Zinnia's Trust, Delta Reign, pokemontcg `me6-140`, tcgdex `me06-140`
- Mega Golurk ex, Delta Reign, pokemontcg `me6-137`, tcgdex `me06-137`
- Ancient Mew, Miscellaneous Cards & Products, pokemontcg `miscp-001` (UNVERIFIED — see above), tcgdex `miscp-001`
- Pikachu, 30th Celebration, pokemontcg `me55-040`, tcgdex `30th-040`
- Mew ex, 30th Celebration, pokemontcg `me55-066`, tcgdex `30th-066`
- Gengar ex, 30th Celebration, pokemontcg `me55-090`, tcgdex `30th-090`
- Lillie's Clefairy ex, Ascended Heroes, pokemontcg `me2pt5-280`, tcgdex `me02.5-280`
- Team Rocket's Mewtwo ex, Ascended Heroes, pokemontcg `me2pt5-281`, tcgdex `me02.5-281`
- Team Rocket's Mewtwo ex, Destined Rivals, pokemontcg `sv10-231`, tcgdex `sv10-231`
- Cynthia's Garchomp ex, Destined Rivals, pokemontcg `sv10-232`, tcgdex `sv10-232`
- Mega Charizard Y ex, Ascended Heroes, pokemontcg `me2pt5-294`, tcgdex `me02.5-294`
- Mega Dragonite ex, Ascended Heroes, pokemontcg `me2pt5-290`, tcgdex `me02.5-290`
- Pikachu ex, Ascended Heroes, pokemontcg `me2pt5-277`, tcgdex `me02.5-277`
- N's Zoroark ex, Ascended Heroes, pokemontcg `me2pt5-286`, tcgdex `me02.5-286`
- Mega Feraligatr ex, Ascended Heroes, pokemontcg `me2pt5-274`, tcgdex `me02.5-274`
- Mega Zygarde ex, Perfect Order, pokemontcg `me3-124`, tcgdex `me03-124`
- Mega Gardevoir ex, Mega Evolution, pokemontcg `me1-178`, tcgdex `me01-178`
- Mega Lucario ex, Mega Evolution, pokemontcg `me1-179`, tcgdex `me01-179`
- Charizard ex, Obsidian Flames, pokemontcg `sv3-223`, tcgdex `sv03-223`
