# Stage 6: Session and UI integration

Status: implementation delivered; acceptance limitations recorded in [stage6.md](stage6.md). Owner: Member 4. Prepared and implemented on 7 December 2026. The design/sequence below preserves the original plan.

Sources: [overall plan](../plan.md), [project context](../context.md), [M3 requirements](../M3_description.pdf), and the [Stage 4](stage4.md) and [Stage 5](stage5.md) handoffs. The user-supplied reference image guides the visual layout.

## Objective

Deliver a polished, working Streamlit application with two views: Chat and Podium Prediction. The existing retrieval, prediction, classification, and generation components are ready to connect; session management, form validation, rendering, and logging remain to be implemented.

Approved name: **Huksha** (7 December 2026), replacing the original working name Pit Wall AI. The user approved an imagegen preview based on the attached reference: charcoal surfaces, red orbital emblem and upper-right glow, compact sidebar, centered welcome and suggestion cards, and a bottom composer containing both answer-model selectors. Desktop visual verification is in scope; the user explicitly skipped mobile checks for this redesign.

## Visual direction

| Reference component | Stage 6 adaptation |
| --- | --- |
| Narrow left sidebar | Brand, New Chat, Chat / Podium Prediction navigation, current conversation shortcuts, and visible session context |
| Centered logo and welcome message | Red orbital emblem, “Welcome to Huksha,” and “What's your race question?” |
| Three suggestion cards | Driver statistics, race podiums, and podium prediction |
| Purple atmospheric lighting | Restrained red glow in the upper-right corner and around the focused composer |
| Bottom message composer | Text input and send button, with two clearly labelled model selectors nearby |
| Main conversation area | User messages followed by two model-answer cards side by side |
| Extra product controls | Remove API/community navigation, subscription cards, profile controls, image attachments, music, and voice features |

The sidebar shows actual current-session history rather than decorative conversation entries.

### Color palette

| Purpose | Color |
| --- | --- |
| Primary accent, active navigation, main actions | **`#FF302B`** |
| Main background | `#1B1C1E` |
| Sidebar | `#17181A` |
| Cards and inputs | `#202123` |
| Borders | `#35363B` |
| Primary text | `#F5F5F7` |
| Secondary text and provenance labels | `#ADB0B8` |
| Warnings | `#FFC857` |
| Success indicators | **`#39FF14`** |

Use dark labels on bright red buttons for readability. Defaulted inputs remain clearly readable and editable despite their gray styling. Use success green sparingly for status indicators, accompanied by text or icons.

The approved redesign uses a small local SVG orbital emblem, quiet outline icons, rounded cards, and tabular prediction numerals. Session context remains accessible in a sidebar expander, which opens for pending clarifications. SHAP uses teal positive and blue negative contributions, separate from the red brand accent. The earlier racing stripes and checkered decoration are superseded by the approved preview.

## Implementation sequence

### 1. Application shell and visual system

Add `app.py`, `.streamlit/config.toml`, and shared UI styling under `src/f1_assistant/ui/`.

Implement the sidebar, navigation, welcome screen, suggestion cards, composer, and reusable answer/result cards. Use native Streamlit controls with focused styling and local SVG/CSS decoration.

On desktop, show paired answers and plot/explanation panels side by side. On narrow screens, stack them while preserving model labels and collapse the sidebar. Keep the composer from covering conversation content.

**Completion gate:** both views render with deterministic fixtures, keyboard focus is visible, and the layout works at desktop and narrow widths.

### 2. Session state and conversation routing

Add session state and orchestration modules under `src/f1_assistant/session/`. Store the conversation, resolved entities, requested semantics, pending clarification, selected models, prediction draft, and unique turn/request IDs.

Connect `load_understanding(root, index)` and honor its `proposed_context` and `pending_disposition`. Clarification replies must resume the original request once; ordinary Streamlit reruns must not repeat queries, generation, or predictions.

Display a compact **Session context** panel with driver/team/race/year, cached intent, and reused fields. Keep cache and pending clarification intact after unsupported questions. New Chat explicitly resets the conversation state and stale prediction draft.

**Completion gate:** year-only, driver-only, pronoun, ambiguity, intent-change, and refusal flows work without duplicate execution or cross-session state leakage.

### 3. Grounded chat and evidence inspection

Let users select two distinct approved LLMs:

- `openai/gpt-oss-20b`
- `openai/gpt-oss-120b`
- `qwen/qwen3.8-27b`

Retrieve once, then pass identical evidence and the same prompt style to both models through the existing generation layer. Label each answer with its exact model ID. Preserve the original model labels and answers when selectors change later.

Below each answered question, provide an expandable **Evidence & query** panel containing detected intent/entities, scope, query parameters, Cypher, and raw rows. Race-podium evidence additionally needs the actual graph drawing, node table, edge table, and relationship statements.

Keep clarification and refusal messages in the same thread. Unsupported requests have no retrieval trace. Distinguish observed zero, empty results, database failure, and API failure. Failed model columns show exactly **“API connection error”** with the factual fallback; a successful column keeps its generated answer.

**Completion gate:** both columns share one evidence reference, and all required trace and failure states render correctly.

### 4. Prediction form and validation

Use the same dark shell, with historical/manual mode selection, driver/race selectors where applicable, an ML-model selector, and an explanation-LLM selector.

Organize all **23 editable features** into the five established groups: Grid, Qualifying, Standings, Recent Form, and Geography. Each field needs a readable label, unit/help text, appropriate input type, data-derived bounds, and provenance.

Chat handoffs open this view and prefill the draft. They never run prediction automatically.

The precedence remains: **explicit user input → matching historical pre-race value → documented training default**. Preserve edits across unrelated reruns and visibly refresh affected fields when identities or models change.

The handoff leaves numeric prefilling open. **Proposed policy:** preserve available historical values, use saved imputer values for unavailable historical measurements, and initialize unspecified manual numeric fields from the selected model's exported defaults. Manual defaults remain explicitly hypothetical; flags and counts must stay semantically consistent. This remains a proposal, not a previously confirmed product decision.

Invalid, blank, nonfinite, out-of-range, or inconsistent inputs receive field-specific errors and produce no new probability. Any input change invalidates the previous result.

**Completion gate:** valid historical and manual forms score correctly, and invalid forms cannot score.

### 5. Prediction results and live explanations

After **Predict**, show a timing-board-inspired result strip with podium probability, predicted class, selected ML model, and its saved threshold.

Place the live SHAP waterfall beside the selected LLM's explanation. Include readable positive/negative labels and log-odds units; keep contribution direction visually distinct from the brand's red accents.

Show supporting pre-race graph facts beneath the explanation. Fetch actual finish separately and label it **Observed historical outcome**. Edited historical inputs are labelled hypothetical, with the actual finish still identified as belonging to the original event.

Missing graph support must not hide valid prediction/SHAP results. An LLM failure retains the plot and deterministic explanation.

**Completion gate:** all three saved models work, explanations correspond to the exact scored row, and actual outcomes never enter prediction or explanation inputs.

### 6. Logging, integration checks, and handoff

Implement JSONL persistence for every turn, including clarification, refusal, handoff, and failures. Record exact displayed answers, shared evidence references, prompts, model IDs, timing, available token usage, and explicit nulls for stages not executed.

Address the documented Stage 5 handoff: extend `TurnLog` to accept **`prompt_too_large`** and **`component_error`**, preserve their deterministic answers, and verify logs reload correctly. Both paths skip the provider and store `llm_results` as null. Preserve completed retrieval or prediction evidence for `prompt_too_large`; input-understanding `component_error` retains available decision information with retrieval and prediction null. Prevent duplicate records on reruns and surface persistence failures clearly.

Add focused session/form/logging tests, Streamlit application tests, and a manual visual walkthrough. Exercise the existing 44 QA integration cases through the connected application and record actual outcomes. Keep the known S4-01 false-refusal issue visible as deferred Stage 7 work.

Update the README launch instructions, `context.md`, and Stage 6 completion evidence. The full live model comparison, human ratings, and measured improvement experiment remain Stage 7.

**Completion gate:** integration checks and the manual walkthrough are recorded, turn logs reload without duplicates, and the run instructions describe the implemented application accurately.

## Stage 6 acceptance

Stage 6 is complete when the reference-inspired interface supports the entire demonstrated flow: ask a question, compare two grounded answers, inspect evidence, clarify or follow up, open a prefilled prediction form, edit inputs, and receive a saved-model prediction with live SHAP—all with reliable session state and logs.

Preserve the existing graph schema, source data, saved models, and frozen evaluation evidence throughout integration. Actual implementation, test outcomes and remaining gates are recorded separately in [stage6.md](stage6.md).
