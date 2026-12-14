# Two-slide demonstration

These materials and assertions are synthetic. Start with a blank editable template whose layouts include a title and body placeholder. Save the following invented study card as `note.txt`.

```text
A pilot used one imaging rig to read the two sample groups.
No repeat on another rig was reported.
```

Prepare an audience of methods collaborators who must decide if the observation transfers between instruments. The case freezes two slides and 120 seconds. Use a JSON case with ID `demo-instrument` and a contract with presentation path, evidence mapping, status and uncertainty. Hash the actual note inside the source inventory. Use this ledger and the following plan as working examples.

```json
{"evidence":[
  {"evidence_id":"E1","source_id":"note","locator":"line 1","excerpt":"A pilot used one imaging rig to read the two sample groups.","proposition":"One imaging rig measured both pilot groups.","kind":"method","uncertainty":"Setup details beyond the card are unavailable."},
  {"evidence_id":"E2","source_id":"note","locator":"line 2","excerpt":"No repeat on another rig was reported.","proposition":"The card reports no cross-instrument repeat.","kind":"limitation","uncertainty":"Cross-instrument performance is unknown."}
]}
```

```json
{"case_id":"demo-instrument","constraints":{"audience":"methods collaborators","goal":"judge transfer between instruments","slide_count":2,"total_seconds":120},
 "slides":[
   {"slide":1,"layout":"Title Slide","story_role":"method","kind":"evidence","claim":"One rig measured both pilot groups","evidence_ids":["E1"],"evidence_strength":"direct","planned_seconds":60,"audience_reason":"Make the common instrument clear before discussing transfer.","transition":"Ask whether the setup was reproduced elsewhere."},
   {"slide":2,"layout":"Title and Content","story_role":"limitation","kind":"evidence","claim":"Transfer between instruments remains untested","evidence_ids":["E2"],"evidence_strength":"direct","planned_seconds":60,"audience_reason":"Separate the observed scope from the deployment decision.","transition":"Close on what repeat would address this limit."}],
 "decisions":[
   {"candidate":"Pilot setup and transfer boundary","decision":"included","rationale":"Both facts matter to the fixed decision.","evidence_ids":["E1","E2"],"disposition":"slides 1 and 2"},
   {"candidate":"Historical instrument catalogue","decision":"excluded","rationale":"The note supplies no relevant catalogue.","evidence_ids":[],"disposition":"omitted"}]}
```

For the minimal Q&A contract create a question about portability with answerability `not_answerable` and an answer point stating that no cross-rig repeat was reported. Give both the question and its backup the exact binding `{"evidence_id":"E2","source_id":"note","locator":"line 2"}`. The backup presents the boundary and what evidence would answer the question.

Run the five commands in the Skill with the actual template path, `N=2` and `S=120`. The build should produce two editable pages with native notes. The evidence matrix should show E1 on the first slide and E2 on the second slide, Q&A and backup. The first render report should request review. After actual review, check that the audit sees two PDF pages, two previews and a 120-second plan.
