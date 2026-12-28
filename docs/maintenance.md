# Maintaining Muse Video 2 Demos

## Source of truth

The collection began on 19 December 2026. The [case records](../data/use-cases.json) hold posting accounts, stable source identities, dates, English text and media URLs. The [gallery map](../data/content-layout.json) connects the records to cards. The [configuration](../data/usecase-update-config.json) lists categories and accepted types. Keep drafts, research exports, credentials, local copies of media and review logs outside Git.

## Finding examples

Each example belongs to one of 12 scenes. Keep one GIF example per scene on each README. Put the full set of cards on the corresponding scene page and link each detail back to its own card. Keep the original number and sort numerically within each section. Add any supported technique tags to the JSON and CSV records. Leave the list empty when no technique fits. Update the [case index](browse-en.md) in each language, including entries for comparisons and full prompts.

## Case format

Keep the case number and source ID stable. The linked heading credits the post and its account. The next link returns to the same card in the reader’s language. Follow it with a short viewing cue in bold, a source note, a type and a UTC date. Include the approved attachments and any related sources. Preserve the full original prompt between plain code fences where the source supplies it. Identify transcriptions next to the original image.

## Update checklist

1. Read the [collection scope](collection-scope.md). Check the original source, date, account, model attribution and reuse restrictions. Compare repeated footage with current cases. Use the next unused number for a new example and keep existing links working.
2. Follow the [media policy](media-policy.md). Use one animated preview for each video case, one clickable poster for each complete video and all supplementary images. Place separate comparison clips side by side. Check the public R2 objects against the source files. Use the same shared cover in every edition.
3. Edit the English gallery and detail pages first. Translate titles, viewing cues, source notes and navigation into the other ten languages. Preserve the case order, authors, source URLs, prompt bytes, dates, type values, playback links and return anchors.
4. Update [the source index](../data/use-cases.md), [CSV](../data/use-cases.csv), JSON, credits and category totals together. Read CSV with a CSV parser to preserve multiline prompts. Record changes in [the update log](update-log.md) and [change log](../CHANGELOG.md).
5. Run the checks below. Open the rendered pages on desktop and mobile. Expand and collapse the menu, follow a card and its return link, check embedded images, play every changed clip and verify its source.

## Validation commands

From a clean checkout, use Python 3.9 or later. The checks run offline with the standard library.

```sh
python3 scripts/verify_repo.py --english-only
python3 scripts/verify_repo.py
git diff --check
```

Review any whitespace warning inside a quoted prompt against the original text and its digest. Verify remote links and playback separately. A local file check cannot show whether a video is still accessible.

## Corrections

Keep the original number and source identity for editorial changes. If a rights request affects an attachment, review all editions, the exports and the hosted copy. Record the outcome without disclosing personal information.
