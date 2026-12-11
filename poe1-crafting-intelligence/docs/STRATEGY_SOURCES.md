# Strategies from videos and posts

Two ways to turn a farming or crafting video, Reddit post or guide into a saved strategy. Both stay private: they go into your own database (`data/`, git-ignored), never into the public repo.

## 1. In the app: *Read it*

Farming & Strategies → the strategy form → paste a YouTube or Reddit link → *Read it*.

- The app reads the captions (YouTube, through the installed `yt-dlp`) or the post with its best comments (Reddit). See `API_INTEGRATIONS.md` for the limits.
- It fills in the form: title, patch, source link, the items named with today's prices, and the transcript in the notes. **You write the steps yourself**: the app has no AI (`LOCAL_AI.md`).
- Reddit usually refuses tools without a login. Then copy the post into Notes (and the patch, if you know it) and press *Check pasted text*: same check, same prices.
- *Use as crafting recipe* sends the text to Recipes and suggests crafting steps from it.

## 2. In the chat with Claude

Paste the link in Claude Code. Claude:

1. watches the video with the `watch` add-on (frames and transcript), or reads the post (Reddit only after asking you);
2. writes the strategy in its own words: name, patch, what character it needs, setup, steps, why it works, cost / return / minutes per map with today's poe.ninja prices where the source gives enough, the link and timestamps;
3. runs the patch check below and reads the official patch notes for anything it flags;
4. saves it through the running app (`POST /api/strategies`), or tells you what to paste into the form;
5. tells you what changed since the source's patch and whether it still works.

## The patch check (`backend/poeci/knowledge/patch_check.py`)

- **Which patch:** a "3.xx" in the title or text wins (the newest one named). Otherwise the upload date is compared with the dates of the official patch notes (loaded by *Update* in the app). If the date is older than that list, the patch is "unknown".
- **Status:**
  - *No longer works*: the text names something a later patch removed (e.g. Orbs of Binding in 3.30). Greyed out.
  - *Check for this patch*: made for an older or unknown patch, or a scarab it names is not in today's game data.
  - *Still works*: made for today's patch.
- **Changes since then:** keywords from `patch_changes.json`, each with what changed and a link to the patch notes. The list is written by hand from the official notes; add a section for each new patch (`docs/UPDATE_GUIDE.md`).
- Only known removals give *No longer works*; everything else unclear is *Check*. The check reads words, not mechanics: a strategy can still be wrong in ways the list does not know.
