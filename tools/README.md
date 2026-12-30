# Nightly check (how it runs)

1. Clone this repo (`git clone --depth 1`), then `python3 tools/build.py make-collector` (writes tools/collect.js).
2. In the user's Chrome, open any Seller Central page with the marketplace on **United States**.
   Run the whole text of `tools/collect.js` with the javascript tool, then `window.SS.run('us')` (don't await).
   Poll `[SS.state, SS.progress]` every ~2 minutes until `done` (about 8-10 minutes).
   Read `SS.out()` (array of short strings) and save them joined with no separator as `us.code`.
3. Switch the marketplace to **Canada** (top bar "Genan Market | United States" -> Canada), open
   `/manage/fba-inventory?ref=ngs_inventory`, run `tools/collect.js` again, then `SS.run('ca')` (about 1 minute),
   save `SS.out()` as `ca.code`. Switch the marketplace back to **United States** and check the top bar.
4. `python3 tools/build.py update us.code ca.code` -> rewrites data.json and pallet.json and prints the report.
5. Commit only data.json and pallet.json to main ("Update inventory check <date>") and push.

Rules live in tools/build.py (Dec 25 rules: old ASINs always stay in the parent through the FBM SKU; closed once the GS1 ASIN is live). Never change anything in Seller Central except the marketplace switcher.
The page template is tools/index.src.html (index.html = template + data baked in as a fallback).

Note: the collector saves each finished step in the page's localStorage (key SSjob_<mk>_<date>).
If Chrome puts the tab to sleep mid-run, open a new tab on the same page, paste collect.js again and call SS.run again: it skips what is already done.
Keep the Seller Central tab in front while it runs; background tabs run several times slower.
Important: adding or removing a SKU in data.json changes the collector's SKU numbering. Only do it right after an update,
then run make-collector and commit both together; never decode a code collected with an older collect.js after changing SKUs.

WARNING (Dec 30): submitting the Edit Listing page for a CLOSED listing reopens it (Amazon sets it back to Active).
On Dec 29 the size fix did this to 21 old FBM SKUs; they were closed again on Dec 30. Never submit an edit on a closed
SKU; if an attribute must change on a closed ASIN, close the listing again right after and re-run the check.
