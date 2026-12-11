# Probability models

## Exact

- **Next-mod distribution:** normalised weights of the eligible pool (see CRAFTING_RULES.md). Used by the Craft tab and by `exact_next_mod_probability` for single-mod actions (Exalted, Regal, Augmentation).
- **Annulment:** uniform over removable mods.

## Monte Carlo (estimates)

Used for reforges (Chaos, Alchemy, Essence, Fossil). One reforge draws N mods sequentially without replacement of groups, recomputing the pool after each draw, because slots, groups and tags change. N comes from `assumptions.json`.

Each simulation reports:
- the per-attempt success probability with a **95% Wilson score interval**;
- attempts needed: mean, median, 90th/95th/99th percentiles;
- the share of runs that reached the target within the attempt cap;
- the assumptions used, with their sources and statuses;
- the seed (results are reproducible).

Expected cost is the mean number of attempts × the price per attempt. The 95% cost bound is the 95th-percentile attempts × the price. Neither includes the base item.

## Validation

- `test_sampler_matches_exact_distribution`: a chi-square test of 40,000 sampled rolls against the exact distribution.
- Planned: reference cases against Craft of Exile for the same base, item level and target.

## Known modelling assumptions

See `backend/poeci/knowledge/assumptions.json`.
- `rare_mod_count` 4/5/6 mods in the ratio 8:3:1 (community-measured).
- `magic_mod_count` and `rare_jewel_mod_count` are **placeholders**. Results that depend on them are labelled.

## Route feasibility (Route Planner)

- Spam routes: tries are independent; expected currency = currency over all tries / successful tries (Wald). *Realistic* needs at least 30 successes (relative error about 1/sqrt(successes) ≤ 18%), *uncertain* 1–29, *not realistic* 0 (only a minimum from the 95% upper bound of the chance per try).
- Staged routes (one side first, lock, reroll the other side): stage 1 is estimated from single uses (each essence / reroll rerolls the whole item, so every use is an independent sample); stage 2 from runs that start on stage-1 results, until done or a wanted stage-1 mod is lost. Expected currency per item = stage-1 cost per hit × (stage-2 runs / successful runs) + stage-2 currency / successful runs. Relative error ≈ sqrt(1/stage-1 hits + 1/stage-2 successes); realistic when that is at most 1/sqrt(30), like a spam route with 30 successes.
- Ranking: realistic first, then uncertain (those from fewer than 5 successes last), then not realistic, each group by expected chaos.
