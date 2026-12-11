# Local AI: evaluation (2026-12-11)

Question: should the app use a free AI model that runs on this PC, or keep rules written as code? Paid APIs are out.

## What each job needs

| Job | Needs | Rules (today) | Local AI model |
|---|---|---|---|
| Chances, costs, tiers, which method is allowed | Exact, repeatable, checkable answers | Yes: game data plus simulation, same answer every time, covered by tests | No: a language model can state a wrong number with confidence, and it cannot be tested the same way |
| Reading a guide or post into steps | Understanding free text | Partly: `parsing/recipe_text.py` finds known currency names and repeat words, and the user checks every step | Possible: could understand odd wording better. The result must still be checked by the same rules (`validate`) before use |
| Explaining a route in plain words | Readable text | Fixed "Why" texts per method | Possible, but only as text marked "AI suggestion", never as a number |
| Prices | Current market data | poe.ninja, with fetch time | No: a model knows no current prices |

## Cost on this PC

A local model runner (for example Ollama) is free but needs a separate install, several GB of disk per model, and a lot of memory and processor time while it answers. The app today starts in about 5 s and needs none of that.

## Decision

- All numbers stay rule-based: game data, simulation, poe.ninja. This does not change.
- No AI is built in now. The most useful place for one would be reading guide text into steps. It would be an **optional** add-on that only proposes steps; the rules engine checks them and the user confirms. Its output would carry an "AI suggestion" label and stay apart from verified data.
- Revisit only if guide import fails often on real guides.
