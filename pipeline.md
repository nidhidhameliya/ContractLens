# ContractLens Pipeline

## 1. Architecture overview

ContractLens processes contracts through a Next.js frontend, a FastAPI API
gateway, an asynchronous ingestion and AI pipeline, PostgreSQL storage, Redis
jobs, MCP integrations, and a human approval workflow.

```mermaid
flowchart LR
    U[User or external source] --> FE[Next.js frontend]
    FE --> API[FastAPI API gateway]

    U -->|MCP polling| ING[Ingestion service]
    API -->|Manual upload| PARSE[Document parser]
    ING --> PARSE

    PARSE --> DB[(PostgreSQL + pgvector)]
    PARSE -->|Extracted text| GRAPH[LangGraph pipeline]

    GRAPH --> DET[Detection agent]
    DET -->|Low confidence| MANUAL[Manual review]
    DET -->|Continue| MCP[Usage signals through MCP]
    MCP --> RISK[Risk agent]
    RISK --> FIN[Finance agent]
    FIN --> DEC[Decision agent]
    DEC --> RULES[Deterministic approval rules]

    RULES -->|Below threshold| AUTO[Auto-approved]
    RULES -->|Above threshold| QUEUE[Approval queue]

    QUEUE --> HUMAN{Human approval}
    HUMAN -->|Approved| DRAFT[Action agent creates draft]
    HUMAN -->|Rejected| REJECT[Rejected decision]
    DRAFT --> SEND{Human-confirmed send}
    SEND -->|Confirmed| EXT[Email or Slack through MCP]
    SEND -->|Not sent| DRAFT

    DEC --> CHROMA[(ChromaDB decision history)]
    GRAPH --> DB
    API --> DB
    API --> REDIS[(Redis scheduler/jobs)]
```

## 2. Entry points

The primary frontend-facing entry point is
[backend/app/main.py](backend/app/main.py). It creates the FastAPI application,
starts scheduled jobs, and registers the authentication, contract, decision,
action, MCP, settings, audit, analytics, notification, renewal, vendor, and chat
routers.

Contracts can enter the system through three paths:

1. **Manual upload**
   - A user uploads PDF, DOCX, or TXT data through `POST /contracts/upload`.
   - The API computes a SHA-256 hash, checks for duplicates, parses the document,
     creates a contract record, and waits for an explicit scan request.

2. **Google Drive MCP**
   - The ingestion service searches Drive for contract-related files.
   - Each file is downloaded, deduplicated, parsed, stored, and sent to the scan
     pipeline.

3. **Gmail MCP**
   - The ingestion service searches for emails containing contract attachments.
   - Attachments are downloaded, parsed, deduplicated, and scanned.

The scheduled ingestion pass runs in
[backend/app/common/scheduler.py](backend/app/common/scheduler.py). It checks
configured organizations every minute and consumes the configured per-scan
contract budget across Drive and Gmail sources.

## 3. Document ingestion and parsing

Before AI analysis, the document passes through parsing and deduplication.

### Deduplication

[backend/app/common/deduplication.py](backend/app/common/deduplication.py)
computes the SHA-256 hash of the source file bytes and compares it with an
existing contract that has the same organization and source file ID:

- **Same hash:** the file is an exact duplicate and is skipped.
- **Same ID with a different hash:** the file was updated and is reprocessed.
- **No existing file:** a new contract record is created.

### Text extraction

[backend/app/common/document_parser.py](backend/app/common/document_parser.py)
uses file-type-specific parsing:

- TXT: UTF-8 text decoding
- DOCX: paragraph extraction using `python-docx`
- PDF: text extraction using PyPDF2
- Scanned PDF: OCR fallback using PyMuPDF and Tesseract

If a PDF or DOCX cannot be parsed, or if OCR produces no text, the contract is
marked `parse_failed`. A manually uploaded contract is also marked
`parse_failed` when text extraction fails.

## 4. Contract scan trigger

The scan starts through `POST /contracts/{contract_id}/scan`, implemented in
[backend/app/contracts/router.py](backend/app/contracts/router.py).

The API:

1. Finds the contract within the authenticated user's organization.
2. Verifies that extracted text exists.
3. Marks the contract as `scanning`.
4. Creates an initial LangGraph state.
5. Runs `_run_pipeline` in a FastAPI background task.

The ingestion service uses a background thread for the same pipeline entry
function so scheduled polling is not blocked by analysis.

The standalone agent service also exposes `POST /scan`, but the current
contract-router pipeline invokes the compiled LangGraph graph directly from
the API gateway rather than calling that HTTP endpoint.

## 5. LangGraph state

[backend/app/intelligence/state.py](backend/app/intelligence/state.py) defines
the contract scan state shared by every graph node. It carries identifiers,
extracted clauses, usage signals, risk output, finance output, the final
decision, MCP tool-call records, routing values, and errors.

The pipeline graph is compiled in
[backend/app/intelligence/graph.py](backend/app/intelligence/graph.py):

```text
START
  -> Detection Agent
     -> Manual Review -> END
     -> Fetch Usage Signals
        -> Risk Agent
           -> Finance Agent
              -> Decision Agent
                 -> Approval Rule Check
                    -> Human Approval Required -> Notify -> END
                    -> Informational / Auto-Approved -> END
```

## 6. AI analysis stages

### Detection agent

[backend/app/intelligence/detection.py](backend/app/intelligence/detection.py)
uses a Groq-backed Chat LLM to extract structured JSON from up to 6,000
characters of contract text.

Extracted fields include:

- Vendor name
- Renewal date
- Auto-renewal status
- Notice period
- Price escalation percentage
- Annual contract value
- Currency
- Extraction confidence
- Ambiguous clauses

The graph routes to manual review if the confidence is below
`LLM_CONFIDENCE_THRESHOLD` or if the model output is invalid.

### Usage signals

The usage node fetches vendor usage through the Okta/SQLite MCP server:

- Active users
- Total seats
- Other available usage fields

The MCP call is recorded in the pipeline state for audit and UI display. If the
MCP call fails or the client is unavailable, the pipeline continues without
fabricating usage data.

### Risk agent

[backend/app/intelligence/risk.py](backend/app/intelligence/risk.py) uses the
clause data and usage signals to classify risk:

- `underused`
- `price_escalation`
- `short_notice_window`
- `none`

It also assigns `low`, `medium`, or `high` severity and records evidence.

### Finance agent

[backend/app/intelligence/finance.py](backend/app/intelligence/finance.py)
estimates:

- Current annual cost
- Cost if renewed
- Savings if cancelled
- Savings if renegotiated
- Price escalation percentage
- Currency

The agent clamps estimated cost and savings values when a known annual contract
value is available. If estimation fails, it returns conservative zero-valued
fallback estimates and includes an error note.

### Decision agent

[backend/app/intelligence/decision.py](backend/app/intelligence/decision.py)
retrieves the top three similar historical outcomes from ChromaDB, then combines:

- Extracted clauses
- Risk analysis
- Financial estimates
- Historical decision context

The agent recommends one of:

- `cancel`
- `renegotiate_seats`
- `renew`
- `manual_review`

It also produces a situation, root cause, expected impact, risk level, and
confidence value.

## 7. Deterministic approval rules

[backend/app/decisions/decision_rules.py](backend/app/decisions/decision_rules.py)
checks the final decision outside the LLM reasoning path.

Human approval is required when the expected annual savings exceed the
organization-specific approval threshold. The default is USD 5,000.

An organization can also configure a separate second-approver threshold.
If the savings exceed that value, the decision is marked as requiring a second
approver.

Decisions below the approval threshold are auto-approved as informational
findings. The LLM cannot override these policy routes.

## 8. Result persistence

After the graph returns, `_persist_pipeline_results` in
[backend/app/contracts/router.py](backend/app/contracts/router.py) stores:

- Contract status and last scan time
- Extracted contract clauses
- Detection, risk, finance, and decision agent runs
- MCP tool-call records
- A final recommendation and risk level
- Approval status and approval requirements

The contract detail API also combines the contract, clauses, agent runs, and
decisions into a single response for the frontend pipeline view.

Notifications may include:

- High-risk or medium-risk email alerts
- Approval-request email
- Slack approval notification
- Webhook events
- Dashboard notification records

## 9. Human approval workflow

The approval queue is exposed through `GET /decisions` and served by
[backend/app/decisions/router.py](backend/app/decisions/router.py).
The frontend is implemented in
[frontend/src/app/approvals/page.jsx](frontend/src/app/approvals/page.jsx).

### Approve

`POST /decisions/{decision_id}/approve`:

1. Loads the decision only within the user's organization.
2. Requires a pending decision.
3. Sets the status to `approved`.
4. Records the approver and timestamp.
5. Writes an audit event.
6. Fires a `decision.approved` webhook.
7. Runs the Action Agent to create an email-draft action.

### Reject

`POST /decisions/{decision_id}/reject`:

1. Verifies organization ownership.
2. Requires a pending decision.
3. Sets the status to `rejected`.
4. Records the rejecting user.
5. Writes an audit event and fires `decision.rejected`.

## 10. Action drafting and sending

After approval,
[backend/app/intelligence/action.py](backend/app/intelligence/action.py)
generates a professional draft containing:

- Subject
- Message body
- Recipient hint
- Action type

The draft is stored in the actions table. It is not sent automatically.

The send operation is enforced by
[backend/app/actions/router.py](backend/app/actions/router.py).

Before an action can be sent, the API verifies:

- The action exists within the user's organization.
- The action is not already sent or cancelled.
- The linked decision is approved.
- An approver identity is recorded on the decision.

Email-like drafts can be delivered through Slack DMs when the user has a Slack
identity. If no Slack identity is configured, the action can be recorded as
dashboard-only rather than silently treating it as delivered externally.

## 11. Frontend pipeline

The main frontend API client is
[frontend/src/lib/api.js](frontend/src/lib/api.js).

Important UI areas include:

- Contract upload and contract list
- Contract detail and live pipeline monitoring
- Clauses and agent-run history
- Approval queue
- Action drafts
- Dashboard and analytics
- Renewals
- Vendors
- MCP connections
- Organization settings
- Team management
- Audit activity
- Chat

The contract detail page polls the API while the contract is `scanning`, and
shows the detection, usage, risk, finance, decision, and policy stages as they
complete.

## 12. Scheduled and background jobs

The API gateway starts scheduled Redis-backed jobs for:

- Retention cleanup every 24 hours
- Daily action verification every 24 hours

The ingestion service starts a separate job every minute to poll Drive and Gmail
MCP sources.

## 13. Complete data flow

```text
Upload or scheduled ingestion
  -> SHA-256 deduplication
  -> PDF/DOCX/TXT parsing or OCR
  -> Contract record in PostgreSQL
  -> Scan trigger
  -> LangGraph detection
  -> MCP usage signal lookup
  -> Risk analysis
  -> Finance estimation
  -> ChromaDB historical decision lookup
  -> Decision synthesis
  -> Deterministic threshold and second-approver policy
  -> Database persistence
  -> Email, Slack, dashboard, and webhook notifications
  -> Human approve/reject decision
  -> Approved decision generates a draft action
  -> Human explicitly confirms sending
  -> MCP delivery and audit record
```
