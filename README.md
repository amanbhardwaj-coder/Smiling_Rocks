# Smiling Rocks converter

Run `streamlit run app.py` or `streamlit run Dashboard.py`.

## Confirmation workbook + image CSV (normal workflow)

Upload the client XLSX or XLSX ZIP and the image filename CSV. No reference inventory upload is required when the workbook contains the confirmation columns:

- COLLECTION NAME (the main group)
- Style Name
- Variations (Yes / No)
- Variation Styles (comma-separated base stock numbers belonging to one product)
- Variation Columns (ordered selectable attributes)
- Available Metals (comma-separated colors, e.g. White, Yellow, Rose or White Yellow, White Rose)

The confirmation columns are detected by header names, including staggered header rows. Values may appear anywhere within their numbered product block; conflicting values are reported, and nothing carries into the next product. All present member styles must contain the same Variation Styles membership and ordered Variation Columns. Each style may have its own default metal color. Prices come from the uploaded DC/SRP columns; combined 14K-18K pricing takes priority.

The tool creates variants only for the colors and karats explicitly available on each source sheet, using that sheet’s prices. Two-tone names such as White Yellow represent a single color option. Image filenames do not determine available colors. An absent karat is not created. Old templates without Available Metals use approved saved metal names as a compatibility fallback.

The tool creates one master per Variation Styles group. It selects the first listed eligible style and its 14K variant matching that style’s existing default metal color (18K default fallback only when no 14K exists). Different defaults across member styles are allowed. Missing group members are reported for later addition; conflicting membership among present styles is an error. Available options are derived from actual generated variants in the order specified by Variation Columns (parent to child).

Supported names include Metal, Shape, Carat Weight, Center Carat Weight, Stone Color, Ring Size and Length. Metal includes karat and color. A No instruction means one standalone style and one color. Both 14K and 18K are created only when supplied, and Variation Columns may be blank or NO. Metal availability is generated automatically. Existing size/length policies and curated stone/taxonomy conventions are stored privately in the client template's hidden _VDB_Rules worksheet, without prices or image URLs. The repository contains only a loader, never the private inventory catalogue. Keep that hidden sheet when editing the supplied template. An optional server-only SMILING_ROCKS_RULES_FILE setting can point to a private rule file. Exact-color images come from the supplied CSV, including WY/WR/YR codes with or without numeric suffixes.

Saved catalogue rules retain known classification, stone assignments, titles, barcodes and sizing policies. The client workbook overrides grouping and always supplies prices. New or conflicting metadata, missing color lists, invalid prices or missing size policies generate actionable review reports. Missing images remain blank with a warning. The tool does not silently invent missing instructions. New designs without explicit center markers may need center/side review.

The legacy reference CSV input remains optional for old workbooks without the five columns.

## Batch usage

```bash
python app.py CONFIRMED_CLIENT.xlsx.zip -i IMAGES.csv -o inventory_review.csv
```

Writes the review CSV plus `inventory_review.audit.zip`. Exit code 2 means blocking reconciliation issues remain. Normal quotation-only conversion remains available without `--reference`, but cannot reproduce fields absent from the client workbook. Upload limit is configured to 800 MB for photo-heavy files; the hosting service must have sufficient memory and disk.

## Validation

```bash
python -m unittest discover -s tests
```

Regression coverage includes header aliases, nested XLSX ZIPs, reference field preservation, combined-sheet priority, conflicting prices/SKUs, shared masters, missing source items, invalid prices, new-style isolation and exact-color image matching.

## Every-master, every-column validation

Full-inventory mode audits every named reference column for every master group. Reports include:

- `master_trace.csv`: original/generated/expected master, linked styles, source rows/default colors, eligible 14K variants, missing members, and exact selection rule (same base first; then an existing group member; otherwise retain the original).
- `master_column_audit.csv`: every column for every master, with lineage, populated counts and complete distinct reference/generated values.
- `availability_audit.csv`: observed options, expected options, supported dependency columns, and unresolved rules.
- `availability_repairs.csv`: supported option-list corrections, SKU by SKU.
- `master_validation_issues.csv`: structural, numeric, image, title/carat, stone, barcode and option-policy checks.
- `column_rules.csv`: source/generation rules for every business column.

Available Metals, Config field 11, Center Carat Weight, Shape and Config Field 6 are derived from actual master members. If the reference proves that a list depends on another selected field, that dependency is used. An unexplained or ambiguous rule blocks readiness instead of being replaced by a guessed global list. Center Carat Weight and its available options use normal numeric text without trailing zeros. Numeric lists are deduplicated and sorted in ascending order when repaired; equivalent formats such as `1.0`/`1.00` compare numerically.

Available Ring Size and Available Config Field 7 are validated as explicit policies because the file contains no corresponding scalar size/length variation columns. Their full ranges cannot be inferred from one quoted sample size. The tool preserves these lists, reports invalid increments/order, and requests an approved policy rather than inventing sizes or lengths.



## Uploaded barcode sheet

Upload an optional CSV or XLSX in either UI, or supply it to the automation:

```bash
python app.py CLIENT.xlsx --images IMAGES.csv --barcodes BARCODES.xlsx -o inventory.csv
```

Python callers can pass `barcodes=path_or_file` to `convert`, `convert_with_reports`, or legacy `build_inventory`. Match headers `Stock Number` and `barcode No`; header names are case/spacing insensitive. The barcode merge runs after all inventory generation and saved-rule mapping, so uploaded matches override historical barcode values.

Matching uses the complete variant stock number, including karat and color. No base-style or master-stock fallback is used. Multiple barcodes are retained as text and joined with ` # `; repeated stock rows are combined and duplicate codes are removed. Valid existing values survive blank or missing upload matches, with warnings. Explicitly invalid uploads do not fall back to existing barcodes unless another valid upload matches the same SKU. A valid barcode assigned to different output SKUs blocks readiness.

Keep barcode cells as text to preserve leading zeros and all digits. XLSX numeric cells with an explicit zero-padding format preserve that padding. Scientific-notation text and Excel numeric values longer than 15 digits are rejected. Affected barcode fields remain blank unless a separately supplied valid upload exists; invalid historical codes are discarded, including when no barcode sheet is uploaded. Valid tokens in historical multiple-code lists remain intact. The converter does not guess missing digits.

The audit ZIP includes `barcode_audit.csv` and `barcode_source_issues.csv`, plus matched/unmatched/unused/invalid counts in `summary.json`. Missing matches and invalid source/saved values are warnings. Actual collisions between valid barcode values remain errors. Summary fields include barcode_invalid_source_rows, barcode_invalid_saved_rows and barcode_invalid_blank_rows. Review unmatched and invalid counts before importing. The upload remains optional for older integrations.



## Reviewed client master and material exclusions (December 2026)

Use the current client master **with its hidden `_VDB_Rules` sheet intact**. Alternatively set `SMILING_ROCKS_RULES_FILE` to the private `smiling_rocks_rules.json.zlib` delivered with it. The plain client catalogue has no approved metadata payload by itself. Deploy the Python code and the matching private rules together. Keep the workbook and rule catalogue out of this public repository.

- Silver and finding/component rows are currently excluded pending material, SKU suffix, and price-source confirmation. No gold variants, suffixes or prices are invented for them.
- Any unknown DEFAULT METAL COLOR excludes its entire source block and produces a row in `quarantined_source_rows.csv` (style, sheet, source row, original value and action), while healthy blocks continue. This also applies to wrapped XLSX ZIPs and reference mode. A substring such as White inside White Silver does not imply gold.
- Quotation-only conversions now emit an audit when rows are excluded. All-excluded workbooks return an audited empty review result and exit 2, never an importable empty feed.
- Explicit Silver, Sterling Silver and Finding labels (including karat-qualified Finding) are intentionally excluded and audited without blocking the client-workbook export. Unrecognized materials and reference-mode group omissions remain unsafe for full replacement. An empty candidate never publishes. See `approved_excluded_source_rows` and `unapproved_excluded_source_rows`.
- `partial_output: true` and `safe_for_replacement: false` mean **update-only review**, never delete-missing/full replacement. `publish_ready` stays false for partial output. A valid partial quotation export can exit 0; genuine source/mapping conflicts still exit 2 after the CSV and audit ZIP have been written.
- Do not make n8n send files to `/Jewelry` solely because a CSV exists. Read `summary.json` in the audit ZIP. Full replacement requires `publish_ready: true` and `safe_for_replacement: true`. Existing blocking price/group/metadata conflicts still require confirmation.
- Saved profiles contain reviewed stone, classification and size conventions, never DC/SRP prices or image URLs. Uploaded prices always win when unambiguous. Barcode uploads continue to match exact variant SKUs and preserve text/leading zeros.
- Reviewed instruction fallbacks only apply to the exact unchanged source instruction fingerprint, and can fill grouping/variation instructions only. They cannot override uploaded colors, defaults or prices. Changed instructions are validated normally.
- Previously approved source stone codes may reuse an unambiguous profile only while the exact source stone fingerprint remains unchanged. New codes, changed stone composition/weight, and ambiguous saved profiles remain audit errors.
- Parent-to-child order is Metal, Shape, Stone Color, Center Carat Weight, Carat Weight, restricted to the declared applicable fields. Constant scalar details do not become selectors. Size/length policies are retained.
- A source member present with unresolved conflicts is not a missing future style: its whole related group is held rather than reassigned to another master.

Tests: `python -m unittest discover -s tests -q`.

### Deterministic client master resolution

For confirmation-workbook uploads, an explicitly combined 14K–18K source still
takes priority. Within the preferred source records, retain the first record for
each style/purity, including its DC and SRP. Retain the first saved profile for
repeated exact SKUs. Audit the discarded duplicate records; do not average prices.

Process Variation Styles lists in first source occurrence order. A previously
claimed style is skipped in later groups, so it can belong to only one master.
A later group can still generate its unclaimed members. The first usable
14K variant in the surviving ordered list and its default color is master; use the first available 18K default only for an 18K-only group.

Use Available Metals independently for each purity, including its own source default.
Blank lists use reviewed options of that purity when present, otherwise the supplied default. Existing explicit colors remain authoritative;
never infer colors from an image filename. Reconcile redundant Yes/No flags from
explicit linked styles and colors when possible. Missing metadata may use an
unambiguous existing mapping; ambiguous classification and non-metal selector
differences are still reported as review issues. Options are recomputed from
final generated group members. Metal is included when generated metal options
differ; other fields require applicable variation declarations.

Additional stone aliases are recognized by the workbook parser. Existing
reviewed center/side assignments are preserved, and newly recognized stones are
included in Comments. Unrecognized aliases still require review. No Silver or
finding stock numbers are invented. The existing saved rules remain compatible
with these changes.

If Carat Weight is declared and group weights differ, fill missing CF11 from
the generated Weight. A non-selector's varying values are not blocking merely
because the values vary: keep them as details if the declared selectors
distinguish the styles. Conflicting nonblank values within one design remain
review errors. Distinct styles sharing the same selection combination are
audited without deleting either SKU.

## Karat-specific metal options (2026-12-23)

Each explicit Available Metals cell applies only to its own karat. Include the actual default for that karat; never infer metal from stone color or copy color lists across karats. WY/WR are single two-tone colors. The per-group available lists are recalculated from actual variants, conditioned on earlier declared selectors; constant detail fields are not made selectable. Center Carat Weight stays normalized without forced decimal padding. In Available Center Carat Weight, whole-number options use one decimal digit (2.0), and fractional values retain their precision (2.16, 0.168). Other weight and price formats remain unchanged.

### Display selectors

Zero side carat weight is exported as blank. In confirmation-workbook conversion, when both carat selectors are declared and vary, prefer Center Carat Weight if complete and sufficient to distinguish children in the metal/shape/color context; otherwise use Config field 11 when complete and sufficient. If neither alone can represent the group, hold it for review. Both scalar details are preserved; only one availability field can be active. For all available-option fields, hide single-option lists (including conditional child lists).

### Dec 30 client-confirmed display rules

- Product titles use the nearest 0.25 ct (half-up at a midpoint), with two
  decimal places; weights below 0.25 ct retain the actual displayed weight.
  Zero-weight items have no carat text.
- The description, Weight, stone details and selectable carat values retain
  actual weights; the title bucket is never used for pricing or grouping.
- White diamond details show E-F/VS. Colored stone details have no color-grade
  or clarity-grade suffix. Mixed stone aggregates do not claim a white
  diamond grade; identifiable white stone detail lines still show E-F/VS.
- The pricing input `Center Color` remains White, Yellow or Colored (or blank
  if not known); it is not the frontend color-grade field. Do not display that
  pricing category as a diamond grade.
- The private Dec 30 rules preserve previous group decisions and pricing-center
  approvals. New client grouping corrections remain the responsibility of the
  uploaded master. No private profiles belong in Git.

## Evidence-based resolution (2026-12-31)

`source_resolution.py` settles recurring client-file problems only when the evidence gives one answer. Each use is a warning in `issues.csv`:

- `source_stone_change_verified`: edited stone lines still equal the saved pieces, shapes and weights and add up to Total Dia. CTS.
- `source_stone_details_refreshed`: stone details differ from the saved profile; rebuilt from the workbook because every line is recognized and adds up. Lines that do not add up remain the error `source_stone_data_changed`.
- `center_taken_from_source`: a declared Shape/Center Carat Weight selector was blank or materially wrong in the saved profile, and the workbook has exactly one main single-piece stone.
- `standard_option_range_used`: Ring Size/Length is declared but blank. Filled only when at least 99% of the saved inventory uses one identical range.
- `group_membership_recovered`: a row's Variation Styles omits the row itself. Uses the other karat sheet, or the single sibling list naming it. No evidence remains a blocking error.
- `variation_column_spelling_corrected`: clear misspellings such as `Shpae`.

### Client file is the source for stone details

Stone Info, shapes, pieces, center and side weights are rebuilt from the workbook whenever its stone lines are all recognized and add up to Total Dia. CTS. Saved records only decide which client stone is the center, because the workbook has no center marker. A blank saved center weight stays blank, so its stones remain priced as side stones. `saved_center_not_in_client_lines` lists styles whose saved center is not in the client's lines; those keep their saved details until confirmed.
