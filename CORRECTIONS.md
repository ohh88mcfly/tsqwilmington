# Draft data — please correct

Everything on this page was written by me, not taken from a dataset. Three tiers,
by how much I could actually stand behind it:

- **verified on a real menu** — I read the prices off the venue's own menu page.
- **from the venue's own description** — their site or listings describe the place
  this way; the price band is still my read.
- **INFERRED — no source** — I had nothing but the kind of place it is. These are
  guesses. 16 of 32.

## verified on a real menu  (6)
| Place | Band | Note ||---|---|---|| bardea food & drink | `$$$` | Italian small plates downtown. Appetisers $16-24. || Chelsea Tavern | `$$` | Downtown tavern. Sandwiches $16.50-18. || Crow Bar | `$$` | Chef-driven small plates and an elevated cocktail list. Starters $8-24, large plates from $18. || Kelly's Logan House | `$$` | Oldest Irish bar in Delaware, and the oldest continuously family-owned Irish bar in the country. Wings $14. || Le Cavalier | `$$$` | French brasserie in the Hotel du Pont. Mains $28-46; reviewers put a meal near $75 a head. || The Quoin Restaurant | `$$$` | Wood-fired Northern Italian in the Quoin Hotel. Lunch plates $14-18. |
## from the venue's own description  (10)
| Place | Band | Note ||---|---|---|| Bardea Steak | `$$$$` | Named #49 best steakhouse in North America, 2025. Premium steaks. || Brew Ha ha | `$` | Local New Castle County coffee chain, described as a boutique cafe experience. || Cavanaugh's Restaurant | `$$` | Downtown lunch room, weekdays only. || China House | `$` | Chinese kitchen doing mostly takeout. || Dragon City Chinese Restaurant | `$` | Chinese takeout, dine-in or to go, described as affordable. || Evelyn’s Soul Food | `$` | Soul food on Maryland Avenue, open from 8am. || Faire Cafe | `$$` | Coffee, sandwiches and cocktails on West 9th. || Gallucio's | `$$` | Trolley Square Italian with billiards, karaoke, trivia and a back patio. || SouthEast Kitchen | `$$` | Thai and Vietnamese cooking, pad thai through to pho. || The Post | `$$` | Eclectic barbecue in Forty Acres, beside Trolley Square. Dinner only, Tuesday to Sunday. |
## INFERRED - no source, please check  (16)
| Place | Band | Note ||---|---|---|| Books Coffee | `$` | Coffee shop. || Boston Market | `$` | Chain rotisserie chicken, counter service. || Dunkin' | `$` | Coffee and donuts. || Dunkin' | `$` | Coffee and donuts. || Dunkin' Donuts | `$` | Coffee and donuts. || El Diablo Burritos Trolley Square | `$` | Burrito shop, build-your-own. || Gianni's Pizza | `$$` | Neighbourhood pizza and Italian. || Grotto Pizza | `$$` | Delaware-born pizza chain; the Original is the order. || Holden's Speakeasy | `$$` | No public menu or description found - not verified. || Jimmy John's | `$` | Chain sandwiches, weekday lunch only. || KFC | `$` | Chain fried chicken. || McDonald's | `$` | Chain burgers, open very late. || Snack Bar | `$` | No public menu or description found - not verified. || Starbucks | `$` | Chain coffee. || Taco Bell | `$` | Chain Mexican, late hours. || Unique | `$$` | No public menu or description found - not verified. |

## Signature dish picks  (check these too)
| Place | Dish | Where it came from ||---|---|---|| Grotto Pizza | The Original pizza | Delaware since 1960 || Kelly's Logan House | Wings | $14 || Crow Bar | Fig toast | named in reviews || Le Cavalier | Filet au poivre | $46 || Chelsea Tavern | Chelsea philly cheesesteak | $17.50 || bardea food & drink | Beef tartare | small plates from $16 || The Quoin Restaurant | Burrata | lunch $18 || Bardea Steak | Premium steaks | Top 50 in North America, 2025 |

## Still empty

`happyHour`, `brunch` and `tags` exist on every record and are `null`. The rows
already render them when present — reporting the shape, not asking you to guess
it:

```json
"happyHour": { "days": ["mo","tu","we","th","fr"], "start": "16:00", "end": "18:00", "deal": "Half-price drafts" },
"brunch":    { "days": ["sa","su"], "start": "10:00", "end": "14:00" },
"tags":      ["patio", "late night", "live music"]
```

## Grounds for the bands

- `$` under about $15 a main · `$$` $15-25 · `$$$` $25-45 · `$$$$` $45 and up
- Real menu figures that set the top of the range: Le Cavalier mains $28-46,
  Bardea Food & Drink appetisers $16-24, The Quoin lunch $14-18,
  Kelly's Logan House wings $14, Chelsea Tavern sandwiches $16.50-18,
  Crow Bar starters $8-24.
