BROWSER-CHAT INSTRUCTIONS

AGENT 1
1. Start a fresh browser chat.
2. Upload agent-1/browser-packet.csv.
3. Open agent-1/prompt.txt and paste its entire contents into the chat.
4. Request the completed download agent-1-ratings.csv.

AGENT 2
1. Start a separate fresh browser chat.
2. Upload agent-2/browser-packet.csv.
3. Paste the entire contents of agent-2/prompt.txt.
4. Request the completed download agent-2-ratings.csv.

The browser raters need no repository, Python, local paths or terminal commands.
Each rates the same 240 answers in a different anonymous order. Do not share the
organizer folder, quantitative results, original model identities or the other
rater's results with either chat. Ratings must be identified as AI-agent ratings.

IF THE WHOLE PACKET IS TOO LARGE OR FILE DOWNLOADS ARE UNAVAILABLE
Use that agent's browser-batches/batch-01.txt through batch-12.txt instead.
Upload one numbered file at a time, with the same prompt. Each file contains
20 full answers and the rubric. Collect 12 compact CSV results for that agent.
If the chat returns fenced CSV, copy only the contents inside each CSV block
to a .csv file; exclude the fences and progress messages. The prompt also allows
20-row replies from the full packet: say Continue until all 240 IDs are covered.
Never treat a partial reply as a completed 240-answer assessment.

When both chats finish, return their two full CSV files (or all their batch CSV
files) for validation and merging. There is no need to repeat the original
questions and answers in the returned files; their IDs recover the originals.

FOR THE ORGANIZER
Keep organizer/mapping.csv and organizer/manifest.json. The original packet.csv
files and their answer hashes remain unchanged. The browser upload files contain
only item_id, question and answer. All scores remain unassigned until the raters
return their assessments. No agents have been launched by the preparation script.

Optional local validation of a downloaded result:
  .\.venv\Scripts\python.exe -B scripts/qualitative_sheet.py validate evaluation/qualitative/report-llm-v1/agent-1/packet.csv <downloaded-agent-1-ratings.csv>

To combine a complete set of batch CSV files into one validated file:
  .\.venv\Scripts\python.exe -B scripts/qualitative_sheet.py combine <original-packet.csv> <batch-01-ratings.csv> <batch-02-ratings.csv> ... --output <agent-ratings.csv>

After both files validate, merge with their actual download paths:
  .\.venv\Scripts\python.exe -B scripts/qualitative_sheet.py merge evaluation/qualitative/report-llm-v1 --rater1 <agent-1-ratings.csv> --rater2 <agent-2-ratings.csv>

The merge creates organizer/results/merged-ai-ratings.csv and summary.json.
It preserves both independent scores, flags, reasons and exact causal quotations,
and reports means and disagreements without replacing scores with a consensus.
Original agent outputs and source answers are never overwritten.

The assignment asks for scores filled in by hand. This requested workflow uses
AI-agent assessments and must be described accordingly in the report.
