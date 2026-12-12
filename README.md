# FlickFind (upgraded) — free AI movie & TV recommender


## What's new

- **Ask AI tab** (in the ✦ FlickFind AI popup): type things like *"feel-good Hindi comedy"* or *"a mind-bending series like Dark"*. The AI turns it into a search plan, FlickFind fetches **real** titles from TMDB, then the AI picks the best ones and explains why. It can only choose from titles TMDB returned, so it can't invent movies.
- **Personal picks**: your Watched list is hidden from results, and your Watched/Wishlist titles guide the AI.
- **Still works if the AI is down or out of free quota** (falls back to normal ranking).
- **Much faster**: keyword lookups now run in parallel, TMDB answers are cached.
- **Bug fix**: the genre boxes now actually influence results (they were compared by id vs. name before).
- **Light enough for free hosting**: PyTorch / sentence-transformers is now optional (it needs ~1 GB; free hosts have ~512 MB).
- **Safer**: secrets only from environment variables, `DEBUG` off on the server, Postgres support, TMDB/JustWatch attribution in the footer.


