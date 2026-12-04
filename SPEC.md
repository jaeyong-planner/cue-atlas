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

Discovery applies Unicode normalization and case folding. For example, Korean or English titles can also match by their derived initials. Other languages can use original-script names and explicit aliases without transliteration. An atlas has its own label namespace. When several candidates match, hosts ask the user to select a key. Only exact keys may start a run. New ledger events carry compact discovery metadata. A long-lived host reuses its in-memory catalog until the ledger changes. Searching legacy events may read old document headers and bodies. Existing v0.1 documents can be read by v0.2. Older clients require an upgrade before writing the extended format.

An anchored Cue stores a relative Markdown path, paired marker ID, source commit and SHA-256 of its pinned UTF-8 excerpt. The operator selects the Git source directory. Checks inspect the committed HEAD. Moving the marked paragraph within the file preserves its identity. Changed, removed or ambiguous markers require review. Refresh links through the Version Gate. Renamed files require an explicit link update.

Run start pins the selected Task or Route and the versions needed for its plan. Each checkpoint stores the active step, reported evidence, selected option, failed attempts and sequence number. An atomic replacement under the atlas write lock prevents partial updates and rejects stale reports. A changed pinned version or unverified source blocks advancement. Review the revised inputs and start a new run. A fail returns to the configured local step. Once retries are exhausted, only the local operator can authorize another retry cycle. Five recent history events are returned with the current checkpoint. The full history is paginated.

Each optional choice has a stable key, display label, reason and a forward destination within its Route. The default recommendation can be superseded by an after-failure recommendation when a failed check returns to the decision. Recording a successful decision requires an explicit choice and evidence. Run step outcomes are reported observations; the protocol does not execute checks, verify their truth or imply human approval. The context budget covers the rendered Cue fragment, excluding structured metadata and tool transport. Inter-host handoff requires access to the same atlas including its run files, and a compatible Git source checkout. The lock coordinates writers on one shared local filesystem; independent clones do not synchronize live execution.
