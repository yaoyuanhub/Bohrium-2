---
name: research-talk-content
description: Plan and construct an editable research talk from supplied evidence for a fixed audience, goal, duration and template. Use for page-level academic narratives, speaker notes, source maps and audience-specific discussion preparation.
---

# Organize a research talk

Read the case, task and actual files before making scientific statements. Work in `/app/work` and deliver in `/app/output`. Use the original `case_id` and every field of `output_contract`. The three fixed cases arrive at runtime. Use the available tools listed in the case environment. Set `SKILL_DIR` to this installation's directory, normally `/skills/weekly-skill`.

## 1. Fix audience, decision and budget

Run the following as soon as the input contract is readable. It preserves earlier work and creates safe placeholders.

```bash
python "$SKILL_DIR/scripts/audit_talk.py" init-result --case /input/case.json --output /app/output/result.json
```

Write a working brief stating the audience's prior knowledge, costly misconceptions, the observable decision or understanding the talk should produce, exact slide count, time and template. Keep required speaking seconds and page count fixed. For discretionary budgets, reserve 60 seconds for changeover or Q&A and divide the remaining seconds among the main slides. If the case fixes the speaking time itself, sum all page times to that value. Do not give extra main pages zero seconds. Preserve partial progress at inventory, plan, build, render and audit.

## 2. Put evidence before slides

Inventory supplied sources with path, role, SHA-256 and read limits. Read PDF pages, figures, captions, tables, source deck and template as applicable. Use exact PDF page/panel, table cell, slide, section, line or equivalent locators. OCR and page renders can support a scanned source with a declared limitation. Keep contradictory observations and identify the governing primary source. Never round or change units, denominators or cohorts to make a number fit.

Create `evidence_ledger.json` with stable IDs, exact source excerpts, narrow propositions and uncertainties. A proposition can be direct, supported, inferred or speculative. Qualify the wording accordingly. Designate only decisive numerical strings as key numbers and place each exact display string on its slide. Bind every source visual to ledger evidence used on the same slide. See [the worked input](examples/minimal.md) and [the artifact contract](references/delivery.md).

## 3. Select a story for the room

- Reviewer or collaboration decision. Decision first, then decisive evidence, rival interpretation, boundary and requested decision.
- Group meeting. Question, progress, current evidence, blockage and next decision.
- Defense. Problem and gap, design, result chain, validity threats and contribution.
- Journal club. Question, design and evidence quality, main result, context and limitations.
- Review or landscape. Scope and selection, agreement, disagreement or evidence gap, implications.

Use the decision to prioritize candidates. Record evidence IDs, inclusion or exclusion, reason and disposition. A constraint or caveat that changes a result remains visible. Count Q&A-only evidence as included. Give each content slide one specific assertion title, a role, precise evidence, a linked visual where available, a timing allocation, an audience reason and a transition to the following slide. Explain genuinely unavailable core roles in `story_gaps`. Identify introductory pages as administrative. Use the actual template's layouts and use a fully qualified layout-part path for an ambiguous name.

Prepare 5–8 context-appropriate questions across controls, alternative explanations, design, numbers, uncertainty and generalization where relevant. Mark each answer as answerable, partially answerable or not answerable. Indicate the missing evidence for an unanswerable question. Each question shares at least one exact locator with a linked backup. Keep backup specifications out of the fixed main-page count. Add transition, oral explanation, caveat and figure pointers in the notes. Preserve the scientific boundary in both the deck and the answer.

## 4. Check, build and review

Write the canonical JSON companions described in [the artifact contract](references/delivery.md). Run with the actual template and use the fixed case values for `N` and `S`.

```bash
python "$SKILL_DIR/scripts/build_talk.py" editorial-check --plan /app/output/talk_plan.json --ledger /app/output/evidence_ledger.json --qa /app/output/qa.json --report /app/output/editorial_report.json
python "$SKILL_DIR/scripts/build_talk.py" build --plan /app/output/talk_plan.json --ledger /app/output/evidence_ledger.json --qa /app/output/qa.json --template /input/template.pptx --output-dir /app/output
python "$SKILL_DIR/scripts/render_talk.py" --pptx /app/output/presentation.pptx --output-dir /app/output --expected-slides "$N" --exporter auto
```

Inspect each rendered page alongside the matching editable page, notes and source. Verify the headline and units, legibility at presentation size, visual fidelity, font substitutions and layout overflow. Save an ordered page review with the five checks specified in the artifact contract. When one page needs a correction, revise the plan or artifact, append a version entry and render again. Use the actual review to finalize the render report.

```bash
python "$SKILL_DIR/scripts/render_talk.py" --pptx /app/output/presentation.pptx --output-dir /app/output --expected-slides "$N" --exporter auto --review /app/work/page_review.json --require-reviewed
python "$SKILL_DIR/scripts/audit_talk.py" audit --case /input/case.json --output /app/output --expected-slides "$N" --expected-seconds "$S" --report /app/output/audit_report.json
```

Fill the original result fields with real outputs and precise uncertainty. Preserve all supporting files. Claim completion after the required files, scientific source checks, real previews and final audit are complete. If material is absent, evidence is inconclusive or a tool fails, identify the specific condition in the result. A missing template may permit a plain editable deck with the template limitation declared. Export failure still permits keeping the editable deck, plan, source map and notes. A constrained duration may require cutting lower-priority claims while preserving decisive results and caveats.
