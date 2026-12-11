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

## Decision (updated 2026-12-11, at the user's request)

- All numbers stay rule-based: game data, simulation, poe.ninja. This does not change.
- **Built in, optional:** *Write with local AI* (Farming & Strategies) asks a free local model through Ollama (`ministral-3:8b`, Apache 2.0, 6 GB, chosen for its open licence and long context) to turn a transcript or post into a strategy draft. Code: `backend/poeci/knowledge/ai_reader.py`.
  - It gets the source plus what the app knows: the source's patch, the hand-checked changes since then and today's prices of the items named.
  - The answer is forced into a fixed JSON shape (Ollama's `format`), cleaned of markdown, and labelled "AI suggestion" in the notes; the original text stays below it.
  - The patch check runs again on what the AI wrote.
  - The reading window is sized to the text (4k steps, at most 32k tokens). A fixed 32k window filled the 12 GB graphics card and made it about 50 times slower while other programs used the card; a 9-minute video now takes about 15 s.
  - Without Ollama or the model the button explains what to install; nothing else depends on it.
- **"Learning" means your own record, not a trained model:** logged real crafts correct the cost estimates (`PROBABILITY_MODELS.md`, "Learning from your crafts"). A model trained on crafting data would only learn a blurrier copy of the exact odds, and our data (hundreds of guides and recipes) is far too small to train or usefully fine-tune one.
