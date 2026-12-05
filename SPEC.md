# Cue Atlas protocol v0.2

A Cue is a key, a one-line summary, a nonempty UTF-8 body and an integer version. Keys are at most 64 characters and match `[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*`. References use literal double brackets, e.g. `[[CHECK]]`. Only previously registered Cues may be referenced in text or steps. References inside returned bodies remain literal. Consumers choose whether to Resolve them in another request. Cue content and step titles are data; clients control their own tool permissions.

## Resolve and Route

The index contains the key, version, summary and its UTF-8 byte length. Resolve deduplicates requested keys in input order. First reserve every requested key and summary and the newline separators. Then include complete bodies in request order when space remains. Unknown keys, malformed references, negative budgets and budgets smaller than the minimal summary set produce an error. The returned `units` counts the UTF-8 bytes in `text`, including whitespace. This offline unit conservatively budgets typical byte-level tokenizers. It does not predict the exact token count of a particular model or charge for the JSON transport envelope.

A Route stores ordered titles and Cue reference lists. Discovery ranks exact keys, translated labels, initials and substring matches. Run returns a prompt fragment and accounting per step. Each step has its own budget. Route rendering never invokes commands or executes a task.

## Version Gate and storage

The atlas is a local directory on a filesystem supporting file locks and atomic replacement. Maintain it through the CLI or MCP adapter. `gate.log` contains one UTF-8 JSON object per line recording key, consecutive version, SHA-256 and evidence. Each committed document is stored in `history/KEY.vN.md`. Front matter enclosed by lines of three hyphens uses JSON (a subset of YAML). Cue bodies follow verbatim. A Route has a steps array in its header and an empty body. Digests cover the complete UTF-8 file. To look up a document, take its latest committed event. The ledger is the visibility boundary.

Creation requires expected version zero. Updates require the exact previous version and preserve the document kind. Writers lock the atlas, validate the content, write a revision through a temporary file, then atomically replace the ledger. An interrupted write before ledger replacement can leave an uncommitted file. Readers ignore it, and a retry replaces it. History inspection replays events and checks references against earlier committed Cues. The protocol assumes a trusted local filesystem owner. Content digests detect inconsistencies; they are not signatures.

Summaries fit 40 UTF-8 bytes. Evidence is nonblank and fits 1,000 bytes. Simple local filters reject common secret, contact-data and instruction-override forms before committing or indexing documents. They do not identify every sensitive string. Only a local operator can select the atlas location or enable MCP writes. Keys and documents cannot select files outside that directory.

## Acceptance example

The README example demonstrates pattern discovery, ordered resolution, budget fallback and two adapters sharing one atlas. Acceptance also requires a successful stdio handshake, immutable history, stale-writer rejection, read-only launch enforcement, intact MIT notices, clean-room installation and a separate independent review before public release.

## Tasks, choices and checkpoints

A versioned Task has a stable key, localized labels, short summary, opaque origin message IDs, ordered prerequisite Task keys and one or more Route keys. Origin IDs associate messages with a Task across adapters. Register Tasks with the CLI. Assemble is read-only. It visits prerequisites in declared order, emits shared prerequisites once, expands each Task's Routes, rejects cycles, and converts local step targets to plan positions. Hosts can page the resulting list. Task status belongs to a run, so multiple executions of the same recipe remain independent.

Discovery applies Unicode normalization and case folding. For example, Korean or English titles can also match by their derived initials. Other languages can use original-script names and explicit aliases without transliteration. An atlas has its own label namespace. Broad discovery returns partial matches, including matches across kinds after an exact key. If the guide cannot fit all current-step summaries, it returns `increase_budget` with the minimum UTF-8 byte budget for retry. Task guidance prioritizes an exact Task key, then exact labels and message references. Multiple exact hits still require selection. A key of a different document kind cannot obscure matching Tasks. Only exact Task or Route keys, or the raw or bracketed identity of a published workflow Cue, may start a run. New ledger events carry compact discovery metadata. A long-lived host reuses its in-memory catalog until the ledger changes. Searching legacy events may read old document headers and bodies. Existing v0.1 documents can be read by v0.2. Older clients require an upgrade before writing the extended format.

An anchored Cue stores a relative Markdown path, paired marker ID, source commit and SHA-256 of its pinned UTF-8 excerpt. The operator selects the Git source directory. Checks inspect the committed HEAD. Moving the marked paragraph within the file preserves its identity. Changed, removed or ambiguous markers require review. Refresh links through the Version Gate. Renamed files require an explicit link update.

Run start pins the selected Task or Route and the versions needed for its plan. Each checkpoint stores the active step, reported evidence, selected option, failed attempts and sequence number. An atomic replacement under the atlas write lock prevents partial updates and rejects stale reports. A change to execution inputs blocks advancement. Editing only Task discovery labels or message origins preserves the active run and its pinned versions. Revising a Task preserves omitted optional lists; clear them explicitly with --clear-labels, --clear-origins or --clear-needs. Missing source configuration returns configure_sources. Source commit IDs record the provenance of captured excerpts; drift compares the marked text in the current commit of the configured checkout. All anchors in a checkpoint transition use one HEAD snapshot and each source file is read once. For actual drift, close the old run locally with evidence, review the revised inputs and start a new run. Closed runs retain their full history and are excluded from active-run guidance. A fail returns to the configured local step. Once retries are exhausted, only the local operator can authorize another retry cycle. Five recent history events are returned with the current checkpoint. The full history is paginated.

Each optional choice has a stable key, display label, reason and a forward destination within its Route. The default recommendation can be superseded by an after-failure recommendation when a failed check returns to the decision. Recording a successful decision requires an explicit choice and evidence. Run step outcomes are reported observations; the protocol does not execute checks, verify their truth or imply human approval. The context budget covers the rendered Cue fragment, excluding structured metadata and tool transport. Inter-host handoff requires access to the same atlas including its run files, and a compatible Git source checkout. The lock coordinates writers on one shared local filesystem; independent clones do not synchronize live execution.

## v0.3 learning during work

v0.3 reads existing atlases. Hosts reading an atlas with learned Cue or observation metadata need the v0.3 reader.

The host LLM extracts a reusable instruction from a performed action. The atlas accepts the report through the write-enabled observation tool or the local CLI. A new step receives an ACT identifier derived from the NFC-normalized instruction and criterion. A matching definition reuses the same identifier. For paraphrases and translations the host can explicitly reuse a discovered Cue. Evidence and display language are independent of step identity. The original report is the evidence on the corresponding version of the append-only work Route.

Work positions start at one. Replaying the same observation at a position preserves the first evidence. Conflicting positions and skipped positions fail. Each observation pins the version of its Cue. The learner looks for a consecutive suffix of at least two steps that also occurs in another work ID. Comparison uses ordered Cue keys, pinned versions and completion criteria. It returns the longest such suffix and the number of distinct other work IDs containing it. The current work never counts as supporting evidence.

Publication accepts the expected work revision and an optional inclusive range. A first occurrence may be published immediately. The workflow Cue identifies the ordered sequence, and its associated Task can be found through the guide. If a pinned Cue has changed, the operator must recheck that step before publishing it from a fresh trace. Repeated publication reuses the workflow and preserves new localized aliases on its Cue and Task. Observation and publication each validate all related revisions under one writer lock and commit them with one ledger replacement. A crash before replacement leaves readers on the prior committed state.

Observation covers steps the host submits. Alternative branches, semantic equivalence between arbitrary descriptions and actual success of the reported action require host judgment. The learned sequence records the path actually observed.

## v0.4 next-step recommendations

At the latest recorded position, match a consecutive suffix of the current work to the prefix of a published, linear learned workflow. Check each Cue version and completion criterion against the content-derived workflow identifier. A workflow with changed Cue inputs, custom branch behavior or new task prerequisites requires explicit review through the usual task or run tools. Unpublished traces can propose recurrent segments for publication through the existing suggestion field.

For each matching workflow return its longest match. A completed match has no next action. Sort unfinished options by descending matched step count and then by stable workflow Cue ID. Ties are alternatives. The result contains the one-based first observation, matched length, remaining length, and the next Cue, title and criterion. The matched range ends at the response's `as_of_position`, including when a client retries an older observation. Returning options leaves task execution and evidence unchanged.

Both adapters read the existing v0.3 ledger format. `work_context` and `work show` accept an offset and a page limit of 1–50, defaulting to five. The total counts all eligible published workflows.

## v0.5 method reinforcement

An ACT Cue identifies a step method; a WF Cue identifies a published workflow. The initial IDs are content-derived. Reinforcement preserves the existing identity and revises its contents under the version gate. Reads of pinned older revisions continue to use the original bytes. Raw chat transcripts are unnecessary. Replayed observations, comparison-only responses and unchanged method refinements add no ledger events. Reporting a new work position stores a versioned observation and evidence.

Step comparisons use exact instruction/criterion fingerprints first. Titles, observed aliases, shared multiword criteria and overlapping instruction terms identify possible matches that need a host decision. Workflow comparisons use ordered steps and criteria for exact matches; similar names or substantially overlapping ordered step sequences produce candidates. Cross-language semantic equivalence requires host judgment. Fresh observations can supply up to 40 distinct derived aliases per step from indexed trace events. Distinct methods can be deliberately registered after comparison.

Published workflow cards carry compact lookup metadata. Readers can select and paginate matches before opening Route files, then validate each rendered Route against its pins. Historical publication pins are reconstructed in ledger order for v0.3/v0.4 cards. Long-lived readers cache up to 512 immutable legacy Route descriptors. A fresh legacy-only process may still open all candidate Routes. When a changed Cue affects a matching workflow, report its published/current versions and affected positions as a recheck action. Revised-input workflows become eligible again after reinforcement. v0.5 is required for writers and readers using reinforced Route revisions.

## Required outcomes and review of unseen names (v0.6)

An observed Step may declare one `outcome` ID matching `[a-z][a-z0-9_]{0,63}`. Tagged steps include the ID in their sequence token and recipe. Untagged steps retain their original token encoding. An outcome belongs to the observed step in its published context. The canonical method ID still derives from instruction and completion criterion. A constrained query filters next steps by exact outcome before sorting and paging. Unknown, untagged and out-of-date routes cannot supply an actionable match. The required set reports its snapshot revision, total and status independently of page offset. Unconstrained requests remain available for exploration.

A learned-method review returns at most ten candidates, its offset, total and the ledger revision. Later candidate pages require that revision. Confirming with the revision checks it under the write lock, except when replaying an identical recorded position. Revisions count committed ledger events in the append-only history of the same atlas. Consumers restart paging after a revision conflict and must revalidate intent before confirming. Candidate review creates no records. Explicit distinct methods can have similar titles.

## Resumption and method creation (v0.7)

A successful observation checkpoints its optional pending `required_outcome` in the work trace, independently of the step token, recipe and Cue identity. On append, an explicitly reported matching outcome consumes the previous requirement, and an explicit next requirement supersedes it. An unrelated observation retains the pending requirement. A read-only `work_context` override applies only to that query. A retry cannot rewrite history or restore an older requirement. Old traces without the optional field open with no pending requirement.

When the effective requirement is absent and at least one eligible next step declares an outcome, the continuation status is `choose_outcome`. The actionable `options` list is empty and `total` is zero. `outcome_choices` lists distinct IDs in lexical order; `exploratory_options` contains the original ranked candidates. Both lists use the requested offset and limit, with separate `outcome_total` and `exploratory_total`. Readers may pin subsequent pages to the returned revision. When all eligible next steps are untagged, the v0.5 exploration behavior remains available.

On a new method fingerprint, an empty inventory creates the first method. Otherwise, if no lexical match exists, return the existing learned step inventory for review in every writing system. If lexical matches exist, the host can request the wider inventory with `review_unmatched`. An explicit distinct choice permits creation; an exact known fingerprint continues to reuse its ID.

## Historical methods and alias discovery (v0.7.1)

Replaying learned Cue revisions indexes their retired instruction/criterion fingerprints. On a new observation, a current exact match takes priority. If only historical owners match, `review_existing` includes `reason=previous_method_revision` and puts those owners first, even when the caller suggests `distinct`. The candidate reports the current version and criterion. Confirm with the current key and review revision after checking the method; describe a materially different method with its own instruction or criterion. An identical retry of an old work position checks the version pinned at that position.

Discovery ranks all distinct confirmed titles in observation order, including titles beyond the former 40-alias indexing limit. Search matches exact text, initials, prefixes and substrings using the same ranking as other labels. Results with more than 40 merged labels expose a preview of the first 40, the full `label_total`, and the `matched_label` when the matching alias is outside the preview. Duplicate observed titles count once. The canonical document label limit remains 40. Both indexes rebuild locally from committed events without migrating the ledger.
## Cross-project handoff

The optional `finish_routine` observation flag identifies a host-verified end
of a routine. Two or more consecutive pinned steps shared with a different work
trace can be published through the normal version gate. The ordered Cue
versions, completion criteria and declared outcomes determine identity. A
related workflow can require review. A work ID identifies one trace; project
identity and behavioral evidence are host inputs.

An optional `routine_label` attaches a witnessed name to the stable workflow.
Its Cue revision stores `verified_workflow_label`; replay indexes that event's
`observed_label` alongside earlier witnessed names. The display label list
remains bounded. Older readers that reject unknown document fields need an
upgrade before opening an atlas containing the new optional field.

`work_handoff` reads one snapshot. A unique current match returns `ready`,
the workflow, next step, instruction and criterion. A known goal restricts
the result to its declared outcome. A workflow query matches confirmed names,
keys and supported initials. A collision, stale revision or unknown workflow
returns a choice, review request or no match. The compact menu previews five
entries; the paginated work context exposes the full candidate set.

### New wording and protected method observations

An optional natural-language `request` on `work_handoff` uses the launcher's
local semantic model. Requests and candidate data go to the configured loopback
port. Exhaustive discovery compares up to 50 eligible published linear workflows. Configured vector retrieval may page beyond 50 against the same snapshot.
The compact cold menu groups identical initial sequences of instruction and
criterion pairs. A known prefix narrows the candidate set. A protected action
can carry a versioned `decision_effect` containing a description and contrasting
outcome names. A unique description may represent that method during selection
when the pinned criterion matches the method. Other candidates use their full
action and test. A returned handoff carries the canonical instruction and test.
A unique outcome is its model-facing label; repeated or untagged outcomes receive distinct local labels. The optional `contrast_descriptions` map gives meanings to declared counterexamples. A method or criterion edit clears the short effect unless it is supplied again with checked evidence. The model’s answer must be a current label, a contrast, or an explicit abstention. Missing usage or malformed output is an error.

Read-only semantic handoff splits the request into consecutive source spans. Boundaries use sentence punctuation and common conjunctions; quotes, abbreviation handling and the supported conjunctions are defined in `task_plan.py`. This is a bounded language heuristic. The local judge groups contiguous spans by deliverable and target and labels each group. Its end positions must partition the entire request in order. Array offsets in `source_spans` count Unicode code points in the original input, with inclusive starts and exclusive ends. A repeated literal or a supported restatement can share a task. A different target may reuse the same Cue as a distinct task. Results are proposals, with order denoting source order. They do not create work IDs, establish scheduling dependencies, or execute actions.

On complete agreement for a single task, return the canonical handoff. For multiple resolved tasks return `split_required`. On partial coverage return `no_match` and include each task’s status in `tasks`. The source spans remain visible on unsupported tasks. An invalid partition or model response is a provider error. A revision change during inference requires review.

When two or more phrases repeat an operation on explicitly distinct named targets, the selector assigns each target its own source span and decision. A model proposal covering multiple explicit targets requires an applicability check for each target. It recognizes matching scope prefixes with distinct identifiers, including quoted names. Each phrase keeps its source span and its own eligibility checks. An unresolved label can recover a peer's Cue only when that Cue leads the local ranking, passes the numerical gate and a separate contract check confirms that specific target. A two-phrase request with an explicit additional duty, or a coordinating conjunction that switches from an executable leader to a counterexample, can be classified directly in two isolated parts.

With a configured loopback embedding model, rank multi-phrase requests and catalogs larger than three methods. Single-phrase requests against smaller catalogs use the full menu. Cache only catalog text vectors by endpoint, model digest and catalog content. Score every eligible operation and contrast using 0.65 × operation cosine + 0.35 × completion-criterion cosine before keeping three executable candidates and two contrasts per phrase. Short references to remaining items borrow 25% of the preceding phrase vector. For multi-phrase requests, up to six eligible operations whose combined action and criterion texts fit in 1,500 UTF-8 bytes can all be shown to the judge.

The direct numerical gate requires raw score ≥ 0.30 and margin ≥ 0.02 after a 0.10 judge vote. A leading counterexample triggers further scrutiny. A disputed standalone selection may pass a separate exact-contract check. When a proposed continuation loses its own gate, the preceding task must already be accepted. An identical restatement can inherit that decision. Otherwise a leading executable candidate or an explicit reference to remaining items permits joint scoring. Both the joint gate and the same-target contract check must pass. Every proposed merge on the vector path checks the target and deliverable, including merges for phrases that pass the raw gate. An additive phrase initially grouped with its predecessor is classified again in isolation against its own candidate menu. An invalid task partition may be retried once with one independent label per phrase. Adjacent model groups may be joined after a same-target check when both point to the preceding Cue or that Cue leads the next phrase's ranking. All calls are local and read-only. The trace distinguishes direct acceptance, contextual acceptance, and independent contract confirmation. It includes raw and adjusted phrase margins. Usage includes chat input/output and embedding query/index counts, including verification calls. A fresh CLI process starts with a cold index.

Reading a decision never registers a label, observation or workflow.

A protected method Cue stores `behavior_digest` over a versioned probe suite
and sorted case/output pairs. The host must execute these probes independently.
Two or more named cases are required. Reuse checks pinned evidence, including
on retries. Missing, conflicting or non-discriminating registered evidence
returns review before writing. A method revision retains its protected behavior.
Guarded publication checks the original step pins, including work created
before the guard. Older clients that reject unknown fields must be upgraded
before opening an atlas containing protected Cues. Passing finite probes
establishes equivalence only to the extent the host's suite distinguishes methods.
