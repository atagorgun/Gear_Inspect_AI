# Standard rules: file format, checks and approval

**The program ships no rule of a real standard.** No formula, table or clause of ISO 1328-1, ISO 1328-2,
DIN 3962, AGMA or ISO 14253-1 is in the code, because no edition was available that may be used and that an
engineer has checked. What exists is the calculation, the checks, the approval and the screen. An engineer
of a company that is licensed to use the standard enters the rule as a data file; no program change is needed.

Never copy numbers from a library search, an AI answer or memory into a rule. Rule files hold licensed
content: keep them in the company and never commit them to this repository.

## Steps
1. Analysis → Standard → **Manage rules** → **Save example file**. Every number in it is invented.
2. Replace every value from the licensed document. Give the file its own `rule_id` and `version`, and set
   `"synthetic": false`.
3. Add worked examples from an independent source (the standard's own examples, or a calculation checked by a
   second person), at least two different ones for each parameter. An example calculated with this program
   proves nothing.
4. **Add rule file.** The program checks the format and calculates every example.
5. When all examples are exactly right, compare formulas, ranges and rounding with the document and press
   **Approve rule**. The approval is stored with name, time and the SHA-256 of that very file.
6. A changed file is a new version and needs its own approval. Only one rule per standard and edition can be
   active; withdraw the old one first.

## Format (JSON, UTF-8, at most 512 KiB)
Numbers are written as text with a decimal point (`"1.5"`), except grades. Results are micrometres.

| Field | Meaning |
|---|---|
| `schema` | `1` |
| `synthetic` | `true` only for invented test rules. A synthetic rule can be used only on synthetic reports |
| `rule_id`, `version` | Name of the rule; the pair must be new for new content |
| `standard`, `edition`, `title` | As printed on the document |
| `source` | The document that was used (copy, licence number, location) |
| `permission` | Why the company may use it |
| `examples_source` | Where the worked examples come from |
| `gear_types` | `SPUR_EXTERNAL`, `HELICAL_EXTERNAL`, `SPUR_INTERNAL`, `HELICAL_INTERNAL` |
| `inputs` | The geometry the rule uses (next table) |
| `grades` | Whole numbers, most stringent first |
| `applicability` | A range for **every** input. Outside it nothing is calculated |
| `definitions` | Optional intermediate values, in order: `{"name": ..., "formula": ...}` |
| `parameters` | One entry per parameter (below) |
| `rounding` | `mode` (`HALF_UP`, `HALF_EVEN`, `UP`) and `steps`: `{"up_to": "10", "quantum": "0.5"}`; the last step has no `up_to` |
| `examples` | `parameter`, `grade`, `inputs`, `expected_um` |

| Input | Meaning | Unit |
|---|---|---|
| `mn` | normal module | mm |
| `z` | number of teeth | – |
| `d` | reference diameter | mm |
| `b` | face width | mm |
| `beta` | helix angle | degree |
| `alpha_n` | normal pressure angle | degree |
| `x` | profile shift coefficient | – |
| `l_alpha`, `l_beta` | profile / helix evaluation length | mm |

Ranges say how the document includes its limits: `over` (greater than) or `min` (from, included), and
`to` or `max` (up to, included).

A parameter has `parameter` (the program's id, for example `F_ALPHA`, `FF_ALPHA`, `FH_ALPHA`, `F_BETA`; the
full list is in `src/gearinspect/domain/parameters.py`), `clause`, `limit` (`UPPER`, or `PLUS_MINUS` for a
signed deviation) and **either** a `formula` **or** a `table`. Table rows have conditions (`if`) and one value
per grade; rows may not overlap. Table values are taken as printed, without further rounding.

Formulas may contain numbers, the named inputs and definitions, `grade`, `+ - * / **`, brackets and `sqrt`,
`min`, `max`, `abs`. The text is parsed, never executed; everything else is refused. Calculation is decimal
with 28 digits.

## What the result means
- The geometry comes from confirmed drawing values or is typed by the user; an unconfirmed value is never
  used silently.
- Each measured value is compared with the calculated tolerance, and the achieved grade of that value is
  shown. The difference to the tolerance printed in the report has its own column.
- The result is a fifth, separate one. It changes neither the device result, the program results by report
  limits and by the drawing, nor the human decision, and it releases no part.
- It belongs to one analysis version. After a correction the calculation has to be made again.
- Matching examples show that the entry reproduces the examples. That the source, edition and examples are
  the right ones is the approving engineer's responsibility.

## Not covered
- Measurement uncertainty and decision rules (ISO 14253-1). Values are compared directly with the limit.
- Overall grade of a gear as a standard defines it; only single values are graded.
- Choice of the applicable standard or edition: the user chooses, the program never does.
- Splines, bevel and worm gears.
