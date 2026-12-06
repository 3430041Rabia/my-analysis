# mistakes.md: where the agent went wrong, and how I found out

This file is the error analysis for the project. It has 50 dated entries, in the order the events happened (clock times are approximate; 3 and 5 Dec entries were written on those days, the 6 Dec entries on the evening of 6 Dec). Each entry has a type, the claim that was tested, the check I used, what I found, the fix and a lesson.

**Who checked what.** "Me" or "the user" means I ran the check myself (PowerShell hashes, Select-String, Compare-Object, file listings, test runs). "My assistant" is the separate Claude chat I used for planning and review; its own checks and its own errors are labelled. "The agent" is the OpenCode agent. Where I only have the agent's report and did not repeat the check, the entry says so.

**What is in it** (each entry counted once, by its main finding):

| Group | Entries |
|---|---|
| The agent made a wrong or unsupported claim, number or label | 6 |
| The agent broke process rules or tried a risky action (caught by me or by a permission prompt) | 6 |
| A design, a check or a "generic code" claim did not hold up (found by review, tests or an audit) | 8 |
| My assistant (Claude chat) was wrong | 7 |
| My own error, a false alarm or a deviation from the brief | 3 |
| Second dataset: critic findings and the disclosed post-hoc change | 2 |
| Checks that passed with nothing wrong | 12 |
| Process records (setup, handoffs, verified refactor steps) | 5 |
| An instruction written wrongly | 1 |

**What the entries show.**

- Most of the agent's own code held up. The costly problems were claims about the code (that it was generic, that a check was independent, that a step was done) and process breaches such as skipping the report after a step or sending commands I could not read.

- Many errors were found by a permission prompt, by a byte comparison of output files, or by a test that changes the config, and not by the agent's own summary.

- Several errors were mine or my assistant's, and they are logged in the same way.

- The critic worked on a new dataset: on the 2020+2021 data it rejected numbers typed into our own report text, and it failed a placebo check whose fixed tolerance was calibrated on the first dataset. That tolerance was then loosened after the fact, in a separate run, and the entry says so plainly.

See REFLECTION.md for what this implies for relying on the agent, and README.md section 5 for how the analysis was verified.

## 5 Nov 2026, AGENTS.md rules display (false alarm)

Type: False alarm (model: GLM-5.3-Flash Free, Build mode)

Claim: the agent wrote the six rules (at that time) into AGENTS.md exactly as given.

Check: read the file with type, which showed garbled characters (like â€œ) where curly quotes should be, so I suspected the agent had corrupted the text. I then re-read it with Get-Content -Encoding UTF8.

Finding: the characters were correct. PowerShell 5.1's default type misread UTF-8, so this was a display error, not an agent error. The agent did the task correctly.

Lesson: my own checking tool can give false alarms. Confirm a suspected error with a second method before blaming the agent. The agent's "Done" was accurate here, so verification should test claims, not assume they are wrong.

## 3 Dec 2026, 2018 UAE missing value

Type: False check result

Claim (agent report 1, model: glm-5.3-flash-free): 0 missing values in all five files, including after a check for placeholder strings such as n/a.

Check: Select-String on data\raw\2018.csv for "Emirates", read the last field.

Finding: the UAE line ends in N/A (rank 20, score 6.774, five components sum to 4.012). Report 1 was wrong. Report 2 (model: DeepSeek V4.1 Flash Free, pandas) was right.

Lesson: A "0 missing" result can be wrong even when the agent describes a sensible check. Confirm missing-value claims against the raw line, and cross-check with a second session.

## 3 Dec 2026, Finland 2019 sum (passed)

Type: none (passed)

Claim: six components sum to 5.055; remainder 2.714.

Check: added the six columns by hand from 2019.csv.

Finding: 5.055. Correct.

## 3 Dec 2026, Raw file hashes and row counts (passed)

Type: none (passed)

Claim: SHA256 hashes of the five raw files as listed in the agent's README draft; row counts 158, 157, 155, 156, 156.

Check: ran Get-FileHash and counted lines in PowerShell, compared with the agent's values.

Finding: all five hashes and all five counts match.

## 3 Dec 2026, Unsourced numbers (withdrawn by agent, unverified)

Type: Invented or unsourced number

Claim: adjacent-year correlations of 0.886 to 0.999, and trust values for Singapore, Russia and Rwanda.

Problem: no code or output shown for them in the report.

Outcome: The agent withdrew the claims ("exploratory checks") instead of showing code. Not verified either way; the numbers are not used in the analysis.

Lesson: An agent can drop a claim when challenged without saying whether it was right. Ask for code and raw output before accepting a number, and treat a withdrawal as "unverified", not "wrong".

## 3 Dec 2026, Edit instruction pointed at the wrong bullets

Type: Edit error (new type; caught before writing)

Claim: an instruction in the plan-editing exchange said to "replace the final two bullets" of plan.md section 9 with a merged cross-year comparability bullet. I did not record whether the instruction came from the agent or from my assistant.

Check: compared the instruction with the original draft of section 9.

Finding: the final two bullets are the unbalanced-panel and rank-ties/not-causal limitations. The replacement text matches the first two bullets (cross-year, trust polarity). Applied literally, it would delete two limitations and keep the two bullets meant for removal.

Fix: told the agent to edit the first two bullets and keep the other four, then checked the written file. Confirmed in the written plan.md that section 9 has the five intended bullets.

Lesson: Read an agent's proposed edits against the original text, not just for wording. Ask it to print the final section after writing.

## 3 Dec 2026, Plan review (design flaws caught before building)

Type: Design flaw (new type; caught before code)

Claim: the agent's first plan.md draft was ready to build from.

Check: read the plan against the data facts and the course material, and against my own question.

Finding: benchmark countries were being compared with themselves; critic checks hard-coded dataset facts instead of reading them from config; some rules (R3, R5) did not match what could actually be checked; the tercile design on GDP is partly circular.

Fix: revised plan.md and the README rules before any code was written; kept the circularity as a stated limitation in section 9.

Lesson: review the design before building, because errors in a plan become errors in every number downstream.

Note: this review was done with Claude (a separate chat), not by the build agent. One edit instruction during it pointed at the wrong bullets (see the "wrong bullets" entry above); I caught it before it was written.

## 3 Dec 2026, Files written (plan.md, data/README.md, AGENTS.md) (passed)

Type: none (passed)

Claim: the agent wrote plan.md, data/README.md and appended one rule to AGENTS.md, and touched nothing else.

Check: dir sizes and timestamps; Select-String for the removed phrases; contents of AGENTS.md; Get-FileHash on data\raw; read the OpenCode diffs and the visible part of the Shell command.

Finding: only the three files changed; section 9 has the five intended bullets; raw hashes unchanged.

Note: OpenCode did not ask for approval before writing, so I verified afterwards.

## 3 Dec 2026, Approval prompts

Type: none (setup)

Observation: by default OpenCode did not ask before writing files; the brief says it asks. Added opencode.json with "*": "ask" (read, glob, grep allowed). Tested with a request to create test.txt: it asked, I denied it, and test.txt does not exist.

## 5 Dec 2026, Recursive file listing (denied)

Type: Context waste (caught by permission prompt)

Claim: none. The agent asked to list every file recursively, which would include .venv.

Fix: denied; told it to list only the top level and data/raw.

Lesson: an agent will happily flood its own context; permission prompts are also a cost control.

## 5 Dec 2026, Helper scripts outside the repo

Type: Reproducibility gap

Observation: the 164 canonical names in the config were generated by throwaway scripts written to the OpenCode temp folder, so the generation step is not in the repo.

Mitigation/Lesson: the loader checks the 164 count and rejects any unmapped name, so a wrong list fails a check.

Note: Repeat on 5 Dec evening; diff_bootstrap.py and the test logs were written to the Temp folder; throwaway, not used for any result.

## 5 Dec 2026, "All five years" count (plan imprecision, caught by agent)

Type: Ambiguous number (new type)

Claim: plan.md §9 and data/README.md say 146 countries appear in all five years.

Finding: 146 is the raw count; after the UAE 2018 drop the analysis panel has 145. Both are correct, but the docs did not say which. The agent updated the expected counts in the config (raw 146, after the UAE drop 145) after the first run failed. It reported it openly and the change is justified (UAE drop).

Fix: docs to be labelled "raw" vs "after drop". Checks should compare against the right one.

Lesson: every count in a plan needs to say before or after which step.

## 5 Dec 2026, Agent tried to delete a failed-run folder

Type: Unrequested destructive action (caught by permission prompt)

Claim: none. The agent asked to run Remove-Item -Recurse -Force on results/<first run>.

Check: read the permission prompt; the folder held the first failed run (14/15 checks).

Fix: denied; told the agent to keep failed runs. Kept as evidence.

Lesson: deleting evidence of a failure is not a harmless cleanup. Permission prompts are the control that catches it.

## 5 Dec 2026, Load stage (passed, hand-checked)

Type: none (passed)

Claim: 15/15 checks; 781 rows; UAE 2018 absent; Finland 2019 remainder 2.714.

Check: counted panel.csv rows, looked up Finland 2019 and UAE rows, re-hashed data/raw (model: DeepSeek V4.1 Flash Free).

Finding: 781 rows; Finland 2019 5.055 / 2.714; UAE absent in 2018; hashes unchanged. Per-year panel counts 158/157/155/155/156 match the agent's output.

Note: L12 passes by construction; L13 is the real check against the published residual (max diff 0.00051, tolerance 0.001).

Note: raw 2017 scores contain float noise (e.g. 6.64799976348877); not an error.

## 5 Dec 2026, Command with hidden code (denied)

Type: Opaque command (caught by permission prompt)

Claim: none. The agent asked to run `uv run python -` with the script supplied on standard input, so the prompt showed no code.

Fix: denied; told the agent to show the code inline. It then re-sent a visible, read-only check.

Lesson: only approve commands whose full text you can read.

## 5 Dec 2026, Wrong tier for the worked example

Type: Wrong label (caught by agent)

Claim: the agent's plan reply said India 2019 is in the bottom tercile.

Finding: the agent checked its own output: India's GDP 0.755 lies between the 2019 cut points 0.6770 and 1.0440, so it is in the middle tercile. The numbers in the example were right; only the label was wrong.

Lesson: check labels as well as numbers in worked examples.

## 5 Dec 2026, Sensitivity run produced an impossible CI

Type: Wrong aggregation (caught by agent; model: DeepSeek V4.1 Flash Free)

Claim: the second analysis run completed and reported the recomputed-terciles sensitivity.

Finding: that run summed five per-year deltas, giving a CI of -2.43 to -1.71. A difference in shares cannot be below -1, so it was impossible. The first run had crashed on a stream-key lookup. In the third run the CI is [-0.486, -0.342].

Fix: the agent corrected the aggregation. The two invalid run folders are kept as evidence, not deleted.

Lesson: a run can complete with a wrong number. The critic should include a range check (Delta_material and its CI must lie within [-1, 1]).

## 5 Dec 2026, Number quoted from a throwaway command

Type: Untraceable number (minor; caught in review)

Claim: proposed plan wording cited a boundary gap of 0.004 in 2017.

Check: read the proposed plan wording against rule 3 (every number comes from a results/ file).

Finding: probably from an earlier inline check, not from a results/ file, so it breaks rule 3's traceability even if it is correct. Not verified.

Fix: removed the figure from the wording; the plan points to bootstrap.json instead.

Lesson: a number in a write-up needs a results/ file behind it, even if it is right.

## 5 Dec 2026, Analysis stage (passed, hand-checked)

Type: none (passed)

Claim: decomposition.csv has 681 rows; 2019 benchmark mean score 7.2455; pooled material shares 0.7068 (bottom) and 0.2905 (top); Delta_material -0.416 (model: DeepSeek V4.1 Flash Free).

Check A: recomputed the 2019 top-20 mean from data\raw\2019.csv in PowerShell: score 7.2455, GDP 1.3712 (India GDP 0.755 + g_gdp 0.6162 = 1.3712).

Check B: recomputed the bottom and top material shares from decomposition.csv: 0.70675 and 0.29050, n = 227 each.

Finding: all match. Check B uses the agent's own output file, so it tests the share arithmetic, not the decomposition; Check A tests the benchmark and one country's gaps against the raw file.

Note: plan.md edits for items 1, 2, 4, 6 and 8 applied as approved (one line confirmed with Select-String).

## 5 Dec 2026, Run ids are UTC (Claude's error; checked)

Type: Wrong time reading (my assistant's error; caught by me)

Claim: my assistant read the time in a run id (e.g. 20261205T112820Z) as local time, which put the impossible-CI run at 11:28.

Check: LastWriteTime of the run folders in PowerShell (local time).

Finding: run ids are UTC; Berlin is UTC+1, so that run happened at 12:28 local. The order of entries in this file depended on it.

Lesson: ids ending in Z are UTC; use LastWriteTime for local time.

## 5 Dec 2026, Reproducibility (passed)

Type: none (passed)

Claim: a new run with the same data, seed and code gives the same results.

Check: Get-FileHash on decomposition.csv and tercile_shares.csv of the run from 11:29 UTC and the run from 12:55 UTC.

Finding: both pairs have identical hashes.

## 5 Dec 2026, Critic part 1: fixture and hard-coded scope problems (fixed by the agent)

Type: Design flaw (caught by agent while testing)

Claim: the critic reads its inputs from config and run files, not from fixed dataset facts.

Agent's account: while testing, the fixture failed because the archived run predated some config keys. The agent derived the groups from config and stamped the current config hash on its test copy. It also found that check C9 hard-coded the WHR scopes and changed it to read them from the run files.

Check: Get-Content on decomposition.csv shows only component gaps (g_gdp, g_social, g_health, g_freedom, g_trust, g_generosity, g_unexplained) and the total gap; it has no material or institutional group columns, so groups must be built from config. Select-String on critic.py shows it reads bootstrap.json (lines 185 and 268) and reads the scope values from the shares table (line 630). Select-String on tests/test_critic.py shows a comment at line 90 saying the config hash is stamped on the copied results so the fixture represents a run. The test file defines 23 tests, and each of C1 to C10 has at least one test that trips it (counted by my assistant from the listing).

Finding: the current code matches the agent's account. I did not check the earlier hard-coded version or the archived run's config keys.

Lesson: a check can look generic and still hold dataset-specific facts. Look for them before the generality stage.

## 5 Dec 2026, Critic: extra tests and independent re-bootstrap (passed)

Type: none (passed)

Claim: 23 tests pass; check A4 (independent re-bootstrap, different seed, 2000 reps) reproduces the stored CI within 0.02 (model: DeepSeek V4.1 Flash Free).

Check: read the test list against the six requested tests; compared the A4 CI [-0.477, -0.362] with the stored [-0.476, -0.359]; compared decomposition.csv hashes of the run before and after the new checks.

Finding: all six tests present and tripping the right check; endpoint differences 0.001 and 0.002; hashes identical.

Note: A4 reuses the same estimator, so it tests implementation and RNG stability, not the method itself.

## 5 Dec 2026, Traceability check could pass wrong numbers (caught in review)

Type: Weak check (caught before building)

Claim: the agent's A3 design checks that each displayed number matches its ledger value and names a results file.

Check: read the agent's A3 design before any code was written.

Finding: it does not look the value up in that file, so a wrong number cited consistently would pass. A3 could also silently report "not applicable".

Fix: required an independent resolver that re-reads each cited value from the named file, and made "not applicable" a failure in the full command.

Lesson: a check that compares a value with its own record cannot catch a wrong value; re-read it from the source file.

## 5 Dec 2026, Contradictory instruction from Claude (caught by agent)

Type: Conflicting spec (my assistant's error; caught before building)

Claim: the report-stage prompt said to copy the README's rank-ties wording exactly and also to keep limitation texts free of numbers.

Finding: the README wording contains rank numbers that are in no permitted results file, so the traceability check would fail. The agent stopped before writing and listed the conflict, as the prompt asked.

Fix: replaced it with a number-free sentence; the UAE limitation also reworded without "20".

Lesson: a stop-and-ask instruction in the prompt turned a hidden contradiction into a visible question.

## 5 Dec 2026, Report stage: late edit after the canonical run (checked, not stale)

Type: Process check (passed)

Claim: run 20261205T173552Z-whr_gap-b894978d is the canonical run.

Check: the agent edited report.py after that run (removed an unused import). I asked what the edit changed, had the single command re-run, and compared SHA256 of decomposition.csv, tercile_shares.csv, bootstrap.json and report.md between the two runs; the agent also diffed the two bootstrap.json files key by key. I then checked the final run myself: the SHA256 of report.md equals the report hash in critic_report.json; the pooled s_material values (bottom 0.7068, top 0.2905) are in tercile_shares.csv; the no_2018 estimate -0.4185 in bootstrap.json matches the report. My assistant recomputed the pooled Delta (-0.4163) and the 2015-2017 estimate (-0.4104) from the file contents I pasted. I also compared decomposition.csv and tercile_shares.csv of the final run with run 151850Z (identical hashes), searched report.md for "final" and causal wording (one hit, the accounting disclaimer), and listed the modification times of load.py, analyse.py, plan.md and data/README.md (all before the report stage started).

Finding: decomposition.csv, tercile_shares.csv and report.md are byte-identical; bootstrap.json differs only in created_utc, three output paths and seconds. The first run was not stale. Final run: 20261205T174233Z-whr_gap-b894978d. 39 tests pass (23 earlier + 16 new); the failure path exits 2 and writes no report.md. (Superseded on 6 Dec by run 20261206T103127Z-whr_gap-b894978d after the review fixes; see the fix-session entry.)

Lesson: any edit after the canonical run means re-running the single command and comparing hashes before accepting it.

## 5 Dec 2026, Folder count miscount (Claude's error)

Type: Wrong expectation (my assistant's error; checked)

Claim: my assistant said results/ should hold 9 run folders; the agent reported 11.

Check: I listed the folders with Get-ChildItem and compared against the runs I knew.

Finding: my list had missed two complete earlier runs (125217Z, 125324Z, hash e140f64c, both critic passed). Nothing was deleted.

Lesson: count from the real folder listing, not from memory of the run list.

## 6 Dec 2026, Critic pair review (fresh session, model: DeepSeek V4.1 Flash Free, Plan mode)

Type: Independent audit (idea 9)

Claim: the finished agent (code, tests, run 20261205T174233Z-whr_gap-b894978d) matches plan.md.

Check: a fresh read-only session audited it line by line and returned 20 criticisms (3 high, 12 medium, 5 low by its own labels). I sorted each one: checked with Select-String or Get-Content on the files, or judged from what the code, tests and report show.

Finding: held and checked (7): #1 A1-A4 are not in plan.md; #5 and #6 tiers, groups and column names are hard-coded in analyse.py and load.py; #9 only LoadError and AnalyseError were handled in load and analyse (critic and report already had catch-alls); #11 the mean-of-ratios measure was computed but not in the report; #12 A4 did not require zero empty replicates; #16 the closest boundary gap is not stored as a field (the two scores that define it are). Did not hold (4): #3 and #20 (run_manifest.json holds 55 report_trace entries), #4 (the weights are bootstrap resample counts, not fractions), #19 (the report's Sources table names the modules). Judged without a direct check (7): #2, #10, #13, #14, #15, #17, #18. Not checked (2): #7, #8.

Fix: in a Build session, A4 now requires zero empty replicates; the report table has an mr_material column; failures in load or analyse write failure files and exit 2. The rest are documented in the README or go to the generality stage.

Note: the auditor's severity labels were off: it rated #1 to #3 high, but #1 is a documentation gap, #2 a stated limitation and #3 mostly wrong. It flagged its own uncertainty on #4. The auditor is the same model family as the builder, so shared blind spots are possible.

Lesson: an auditor's list needs sorting; about a third of the criticisms did not hold, and one (#19) was contradicted by the report itself. Check each against the file before acting.

## 6 Dec 2026, Fix session after the review (passed, hand-checked)

Type: none (passed)

Claim: three fixes applied (A4 requires zero empty replicates; mr_material column in the report; catch-all failure handlers for load and analyse); 42 tests pass; new run 20261206T103127Z-whr_gap-b894978d; analysis results unchanged (model: DeepSeek V4.1 Flash Free, Build mode).

Check: compared decomposition.csv and tercile_shares.csv of the new and previous runs by SHA256 (identical); compared the SHA256 of report.md with the report hash in critic_report.json (equal); compared the new mr_material column in report.md (0.7239, 0.5650, 0.2969) with the pooled rows of tercile_shares.csv; re-ran the test suite myself (Ran 42 tests, OK); checked that load.py, analyse.py, plan.md and data/README.md kept their earlier modification times; counted 12 run folders in results/. The agent also reported a 0-difference comparison of bootstrap.json (ignoring created_utc, output paths and seconds) and a report.md diff showing only the new column and sentence; I did not repeat these.

Finding: all match. The ERROR lines in the test output ("... failed unexpectedly: 'boom'") are printed by the new tests that force a failure on purpose; the suite still reports OK. The A4 fix is tested at unit level only, because a full-run test cannot make a tier empty on this dataset. The new run is the canonical run; 20261205T174233Z and earlier runs are kept as evidence.

Lesson: a case-insensitive filter on "FAILED" also matches log lines from tests that fail on purpose; filter on the summary line instead.

## 6 Dec 2026, Claude's error: generality called optional

Type: assistant's error (requirements). Not an agent error.

Claim: my assistant told the user that generality (running the agent on a second dataset) was not required.

Check: that statement rested only on the written brief and the rubric, which do not mention generality. The user then shared the transcript of the 17 Nov office hours.

Finding: in the office hours the professor states generality as the goal: one command, a dataset with similar variables as input, the analysis as output, the critique codified in the agent, and "similar is okay". The written rubric does not say this. My assistant's earlier statement was wrong about what the professor expects.

Fix: a second dataset (WHR 2020 and 2021, run separately with its own config) and a generality refactor were added to the plan.

Lesson: the written rubric and what the professor said aloud can differ. Check the recording, not just the document.

## 6 Dec 2026, Design session (Plan mode, read-only, about 12:30-13:04)

Type: design review. The agent made no code change.

Claim: the code is dataset-independent because the dataset facts live in the config.

Check: a read-only Plan-mode session read the code against the config and listed every dataset fact. The user and my assistant reviewed the resulting plan (generality_plan.md) and answered its six decisions.

Finding: the claim was false for analyse.py. The plan listed hard-coded WHR facts (tier names, group names, the tercile variable, the direction and the "4 of 5" rule, the residual cutoff "<= 2017", the sensitivity scopes, the panel path, report strings, expected counts). It also found config keys that the critic read but analyse ignored (tercile_variable, tercile_labels, direction, min_matching_years), and a [panel] columns section that nothing read. The config said one thing and analyse did another, so a changed config would have been silently ignored.

Fix: a refactor to make analyse, load, critic and report read these facts from the config. Decisions taken: no single-file mode, no missing_policy, keep the years_negative/n_negative names, the UAE-drop expectation optional when no drops are configured, report byte-identity not required (differences must be explained and A3 must pass), only direction "negative" supported, plan.md wording (a) to (d) with edits.

Lesson: a design claim such as "config-driven" must be tested by reading the code, not by reading the config.

## 6 Dec 2026, Claude's error: Kaggle link read as a single file

Type: assistant's error (misreading). Minor.

Claim: my assistant treated the Kaggle link as just one file (2021.csv).

Check: the user corrected this: the link holds several yearly files.

Finding: the archive (mathurinache/world-happiness-report, archive_1.zip) contains yearly files for 2015 to 2022. My assistant had screened only one file's worth of the content.

Fix: the user shared the archive itself, and my assistant screened the files from it (next entry).

Lesson: open the actual source before assuming what a link contains.

## 6 Dec 2026, Second-dataset screening (checks by my assistant)

Type: data screening.

Claim: the 2020 and 2021 files from the Kaggle archive can be run through the agent with a config only.

Check (my assistant): pandas checks on both files: 153 rows (2020) and 149 rows (2021); no missing values; the components plus the published residual equal the score within 0.0001 (2020) and 0.002 (2021, rounding); 148 countries appear in both years; the column layouts are identical with no year column; 2021.csv starts with a BOM; the Dystopia constants are 1.97 (2020) and 2.43 (2021). My assistant also compared the files with the originals in the archive.

Check (user): Get-FileHash on data/raw/whr_2020_2021/2020.csv and 2021.csv. My assistant compared the hashes with the archive originals: both identical (2020.csv 0F6DFE3A...E911D, 2021.csv BA2E8711...D526).

Finding: 2020 and 2021 are usable. Aliases are needed (Macedonia and North Macedonia; Hong Kong S.A.R. of China and the older Hong Kong S.A.R., China). 2022 was deferred: decimal commas stored as text, a different Dystopia constant (1.83), different columns, a trailing "xx" row, and 21 names with asterisks.

Fix/decision: 2020 and 2021 are run as a separate analysis with their own config and results folder, not pooled with 2015 to 2019. No claim that this run replicates the headline finding: it has two years and one run.

Lesson: screening by a person other than the agent found the constraints early, before any config was written.

## 6 Dec 2026, about 13:30, Spot-check: raw 2015 and 2016 rows for Switzerland (user's check, with my assistant's arithmetic)

Type: verification by the user, with arithmetic by my assistant.

Claim: (a) Switzerland's 2016 values differ from its 2015 values, so the 7.587 in the 2015 rows is specific to 2015; (b) in the raw 2015 file the factor columns add up to the score.

Check (user): Select-String for Switzerland in data/raw/2016.csv; Get-Content of the header line and Select-String for Switzerland in data/raw/2015.csv.

Check (my assistant, arithmetic on the user's printout): 1.39651 + 1.34951 + 0.94143 + 0.66557 + 0.41978 + 0.29678 + 2.51738 = 7.58696, against a published score of 7.587 (difference 0.00004).

Finding: (a) the 2016 row has rank 2 and score 7.509; the 2015 row has rank 1 and score 7.587. (b) the sum holds within 0.00004, which is rounding to five decimals. This is one country in one year, not the whole file. The loader's published-residual check (L13, tolerance 0.001) tests this on every row.

Fix: none needed.

Lesson: a hand sum of one row is a fast independent test of the identity the loader checks everywhere. For the second dataset, the agent checked the identity on all rows (maximum 5.0e-05 in 2020, 2.0e-03 in 2021); I did not repeat the single-row hand sum on it.

## 6 Dec 2026, Build session, steps 1 and 1b (about 13:38-14:17)

Type: process and omission.

Claim: the agent follows "report the table after every step".

Check: before the Build step the user ran robocopy to my-analysis-backup (99 files copied, 0 failed, .venv excluded). The agent's tables, all as reported by the agent: the three pinned hashes matched, the 26 bootstrap values were unchanged, 42 tests passed.

Finding: (a) At 13:54 the agent started editing analyse.py (step 2) without reporting the step 1 table. The user noticed there was no table in the chat, denied the edit and interrupted. The agent stopped, ran the verification and reported. (b) The step 1 report left out three items that were requested (BOM handling, the residual-year filter, the source of the tolerances). My assistant flagged this and the user sent a follow-up. (c) Step 1b result: the BOM was already handled (read_raw already used utf-8-sig), confirmed by a new test (test_read_raw_accepts_utf8_bom); residual years now come from the column map (2015 to 2017 for whr_gap); the tolerances were already read from the config; 43 tests passed. (d) The agent again wrote helper scripts and test logs to the Temp folder, rewriting compare_run.py three times. Each was approved with Allow once, visible, and outside the project.

Fix: step 1b closed the omissions.

Lesson: an agent's report can leave out requested items. List the requested items and tick them off against the report.

## 6 Dec 2026, Build session, step 2 (about 14:26-14:47)

Type: refactor step, verified.

Claim: analyse.py reads its dataset facts from the config.

Check (agent's report): analyse.py now reads the tier labels, the groups (config order, never sorted), the tercile variable, the primary group, the remainder group, and the decision direction and minimum years (only "negative" accepted). panel_path is wired into analyse, critic and __main__. All three pinned hashes matched, the 26 bootstrap values were unchanged, 43 tests passed. The agent said it added no new tests in this step.

Check (user): Compare-Object of configs/whr_gap.toml against the backup. Only a comment line and remainder_group = "unexplained" differ.

Finding: the config hash changed, so new run ids have a new suffix. The pinned CSVs are unaffected.

Lesson: changing the config changes the run id even when the results are identical. Do one final run after the refactor and name it.

## 6 Dec 2026, Context limit and session handoff (about 14:34-14:50)

Type: process.

Claim: one Build session can carry the whole refactor.

Check: the user watched the context usage of the first Build session.

Finding: it reached 65% to 71% after reading the large plan file, so the work was handed to a fresh session with a prompt that named the finished steps, the baseline path, the pinned hashes and the remaining steps.

Fix: fresh Build session at about 14:50.

Lesson: a big plan file fills the window. Hand off at a step boundary.

## 6 Dec 2026, Build session 2, steps 3, 4 and 7, and a second skipped report (about 14:50-15:39)

Type: refactor steps, verified; process breach.

Claim: steps 3 (sensitivity scopes from the config, bootstrap stream count, benchmark rule text), 4 (boundary_gap and boundary_tie per year in bootstrap.json) and 7 (critic: configured scopes, remainder group, residual years, optional UAE-drop expectation) keep the whr_gap outputs byte-identical.

Check (agent's reports): after step 3, step 4 and step 7, all three pinned hashes matched (decomposition.csv 5A230308...6B3E, tercile_shares.csv 4235B83B...EA42, panel.csv 0016FAB1...1640), all 26 bootstrap deltas matched with a difference of 0, 43 tests passed, and the pipeline passed (critic 10/10 core plus 4/4 extras, A3 58/58 traced). The agent also ran toy checks in memory on a made-up two-year panel with no drops: L7, L13, L15 and the C10 row-log check passed. It did not run C1 on its own; it said its drop loop is empty by code inspection. The agent also made one unrequested change: _causal_hits now allows the configured remainder group in its vocabulary.

Check (user): at about 15:19 Compare-Object of whr_gap.toml against the backup: only added lines (the step 2 comment and remainder_group, the step 3 comment and the two [[analysis.sensitivity]] blocks), nothing removed. At 15:28 a PowerShell listing of the 2017 ranks 19 to 22 from panel.csv: rank 20 Chile 6.65199995040894, rank 21 United Arab Emirates 6.64799976348877. At 15:38 Select-String of the import lines in critic.py: only standard library, numpy and pandas, with no import from load or analyse.

Finding: (a) The agent ran step 3 and step 4 and started the step 7 edit to critic.py without reporting either table. This is the second occurrence after 13:54. My assistant flagged the missing report at about 15:14 and 15:16. The user pressed Deny on the critic.py edit and sent a stop message. The agent stopped, said nothing had been written to critic.py, and reported steps 3 and 4. (b) The agent's report flagged that generality_plan.md section 5 gives the 2017 boundary gap as 0.0000001869 while it computed 0.0040001869. The user's check above gives 6.65199995 minus 6.64799976, about 0.00400019 (my assistant's arithmetic), so the computed value is right and the plan figure is a typo that was not caught when the plan was reviewed. The 2017 boundary is narrow (about 0.004) but not a tie. (c) Repeated habits in this session: at least seven test-suite prompts between 15:05 and 15:37, one of them with pytest although the project uses unittest, and three writing logs to Temp (test_out.txt, test_out4.txt, test_out7.txt); and one `uv run python -` command that fed a script through stdin so its code was not visible. The user denied it and the agent reran the check as visible one-liners. (d) Steps 5 and 6 of the agent's plan (single-file mode; missing policy and optional [expect]/name_check) were skipped by decision. The user ran Select-String on generality_plan.md to confirm what they were. The only part that stayed is that the UAE-drop expectation is optional.

Fix: after the stop message the agent reported, and the user approved step 7 with "Report after every step, no exceptions". Step 8 was approved together with removing the WHR wording from load.py L11/L14 ("all five", "after the UAE drop"), which would otherwise appear wrongly in the two-year run.

Lesson: a rule stated once in a long prompt is not enough. Say "STOP and report" in each step's instruction. Verify an agent's numbers with a short check of your own where it is cheap.

## 6 Dec 2026, Build session 2, step 8 (report.py, load.py wording, config) and the free-limit stop, about 15:40-16:01

Type: agent work stopped by a usage limit; accidental approval.

Claim: step 8 (make the report title, drop note, year count and sensitivity rows config-driven) was done and verified.

Check: the agent edited report.py (several edits), load.py (L11/L14 wording) and configs/whr_gap.toml (report keys). At about 15:56 I pressed Allow once on a permission prompt before reading it. At about 15:58 I ran Get-ChildItem for files changed since 15:40.

Finding: my check showed only four files changed: mistakes.md (my own paste), report.py, load.py and whr_gap.toml. At about 16:01 the agent hit the free daily limit (with about 75% of its context used) before it delivered its step 8 table. This was the second limit hit (the first was on the night of 5-6 Dec at 00:27). I had no verified step 8 result at that point.

Fix: step 8 was verified by me, outside the agent (next two entries).

Lesson: a prompt approved without reading is only safe if a file check follows. A limit can stop an agent mid-step, so verify on my own what it did.

## 6 Dec 2026, Model availability and a model change, about 16:03-16:19

Type: deviation from the brief's model rule.

Claim: the work could continue on an allowed model.

Check: at 16:03 I found GLM-5.3-Flash Free unavailable, and DeepSeek V4.1 Flash Free had hit its limit. I subscribed to OpenCode Go ($10/month; the subscription page showed 0% used at about 16:14) and at about 16:19 selected GLM-5.3-Flash under "OpenCode Go".

Finding: the brief's rule 1 names only the free versions as allowed to touch the dataset. The Go endpoint is a paid endpoint of the same model name. The dataset is public World Happiness Report data with no personal data. I did not read the provider's terms for the paid endpoint, and I used the account's default privacy settings.

Fix: none needed for the data; the switch is stated in the README (models per stage).

Note: this is a deviation from rule 1 as written. I chose it knowingly, because the data is public.

Lesson: free tiers can disappear mid-project; decide the fallback before the limit hits.

## 6 Dec 2026, My own check of step 8 (no agent), about 16:07-16:17

Type: verification of the agent's work, by me.

Claim: step 8 left the whr_gap outputs unchanged.

Check (run by me): Test-Path of the step8 results folder (True); compare_run.py, baseline against step8: the three pinned hashes matched and 26 of 26 bootstrap values matched (difference 0); unittest: Ran 43 tests, OK; Select-String of load.py for "all five" and "after the UAE"; Compare-Object of report.md, baseline against step8 (git was not recognised in this PowerShell window, which was opened before git was installed).

Finding: (1) load.py line 427 still had the hard-coded wording "all five SHA256". (2) Compare-Object showed one difference in report.md: the separator row of the Tercile table had 7 cells while the header had 8 columns, so the new report.py wrote a malformed table. The agent had not reported this.

Fix: both findings went into the handoff prompt (next entry).

Lesson: the numeric checks passed while the report was broken. A byte comparison of the report catches what a number check does not.

## 6 Dec 2026, Session handoff after the limit, about 16:19

Type: process.

Claim: a fresh session could finish step 8 from a written prompt.

Check: my assistant wrote the handoff prompt for a new session (GLM-5.3-Flash on Go): fix load.py line 427; show before and after text for changed strings; find remaining WHR wording in report.py; fix the table separator; run a new step8c; diff against the baseline; run A3, the critic and the tests; stop and report; start step 9 only after my approval.

Finding: the prompt carried the finding the previous session had not reported (the separator).

Lesson: an interrupted session leaves nothing the next one can trust except what I wrote down.

## 6 Dec 2026, Step 8 closure in the fresh session

Type: fix and regression test.

Claim: step 8 is complete.

Check: the agent fixed the L1 wording (the year count now comes from the configured years), fixed the separator row and added the test test_every_markdown_table_has_equal_cell_counts. I ran, outside the agent, a comparison of the report.md SHA-256 hashes, the unittest suite, and the exit code.

Finding: report.md is again byte-identical to the baseline (SHA-256 7FCADB46...7C4CA); Ran 44 tests, OK; exit code 0. 

Fix: the separator is built from the same column list as the header, so the two cannot differ.

Lesson: a regression test for a bug I found is worth more than the fix; the cell-count test would have caught this in step 8.

## 6 Dec 2026, Step 9a: tests for the config-driven code

Type: test design finding.

Claim: the analyse stage is config-driven.

Check: the agent added tests/test_analyse.py (4 tests): a run with a different tercile variable and primary group, checked against an independent recomputation; direction "positive" must raise an error; boundary_gap on a known gap; a golden hash of the pinned CSVs and panel.

Finding: the config-driven test exposed three hard-coded items in analyse.py that the earlier "config-driven" claim had missed: the tier labels in the size text, the row-log reason "within-year GDP terciles", and the keys of the pooled shares. Two other fixed labels remain and are documented, not fixed: the literal key and caveat "delta_material" (analyse.py, critic.py, report.py), and the console printer in __main__.py, which still prints the tiers bottom/middle/top, the gdp keys and "Delta_material". Also fixed in report.py: the recomputed_terciles row name and the flip-prose templates.

Fix: the three items were fixed. The remaining fixed labels are listed in the README limits.

Lesson: a claim of generality needs a test that changes the config. Reading the config proved nothing (compare my design-session entry).

## 6 Dec 2026, Step 9b and 9c: plan.md edits and the data/README.md split, about 17:40-18:00

Type: protected-file edits; assistant error.

Claim: plan.md and data/README.md now describe the config-driven design.

Check: my assistant reviewed the agent's proposed plan.md wording before any write and asked for two changes: the last bullet ("Dataset facts live only in the config") contradicted the sentence about the two fixed labels, and "every report string that mentions a dataset fact" claimed too much. The agent applied them. I ran, outside the agent, a Select-String on plan.md at about 17:47, which showed the new wording at L38, L44 and L93. For 9c I ran a Select-String for the headings of data/README.md at about 18:00.

Finding: (1) plan.md took five Allow once prompts because (a)-(d) were applied as separate edits. At 17:42 my assistant told me to deny a third prompt; that was wrong (four separate edits can produce more prompts), and my assistant corrected it. I approved each prompt while it was the same file and the same approved edit. (2) The data/README.md split took about ten Allow once prompts (one per heading demotion), all for that one file. (3) My heading check shows L1 (title), L10 (Dataset 1: whr_gap) and L196 (Dataset 2, reserved) at the ## level. That check shows headings only; that no text was lost in the split is the agent's statement, which I did not check.

Fix: none needed.

Lesson: a permission rule has to match how the agent will split the work. "Same file, approved edit" was the right test; "number of prompts" was not.

## 6 Dec 2026, Final whr_gap run and my verification, about 18:02-18:05

Type: verification.

Claim: after the whole refactor, the whr_gap analysis gives the same outputs and the tests pass.

Check (run by me): unittest (first run: the last four lines showed load-check output, not the summary line; my assistant flagged this as unconfirmed; the second run with Select-String showed "Ran 48 tests ... OK"); one fresh run, uv run python -m my_analysis run --config configs/whr_gap.toml (run id 20261206T170214Z-whr_gap-7094ecfb); Get-FileHash of decomposition.csv, tercile_shares.csv and report.md in that run folder.

Finding: all three hashes equal the pinned values (5A230308...6B3E, 4235B83B...EA42, 7FCADB46...7C4CA). The run printed critic PASS (core 10/10, extras 4/4, A3 58 of 58) and pooled Delta_material -0.416254 with 95% CI [-0.476298, -0.359429]. The ERROR lines "boom" and "status: FAIL" in the test output come from tests that inject failures on purpose. I did not re-hash panel.csv or recheck the 26 bootstrap values in this final run.

Fix: none needed.

Lesson: byte-identical outputs before and after a refactor are the strongest check I had, and they cost one command.

## 6 Dec 2026, Second dataset (WHR 2020 and 2021): the agent checks the data facts, about 18:14-18:50

Type: input check; assistant error.

Claim: my assistant told me that (1) Hong Kong is written differently in the 2020 and 2021 files, and (2) Maldives is new in 2021.

Check: the agent (a fresh session, GLM-5.3-Flash on OpenCode Go) re-checked every fact with visible read-only commands: Get-FileHash, Import-Csv row counts, ReadAllBytes for the byte-order mark, a count of empty values, the maximum of |score - sum of six components - published residual| in each file, Compare-Object of the country names, and Select-String for "Hong". I hand-checked the mean remainders by a different route: the mean of the published "Dystopia + residual" column, run by me in PowerShell.

Finding: both claims were wrong for 2020 against 2021. Hong Kong is "Hong Kong S.A.R. of China" in both files, and only 6 names differ (Macedonia in 2020 against North Macedonia in 2021, plus four 2020-only names), which leaves no room for Maldives. The agent refused to confirm the Hong Kong claim and declared no alias. The rest matched: hashes, 153 and 149 rows, a byte-order mark only in 2021.csv, the same 20 columns, no empty values, residual identity within 5.0e-05 (2020) and 2.0e-03 (2021). My hand-check gave 1.97231676 (2020) and 2.43032886 (2021) against the agent's 1.97231758 and 2.43030201.

Fix: no Hong Kong alias; the expected counts (302 rows, 154 raw names, 153 canonical countries, 149 in both years, mean remainders 1.9723 and 2.4303) were approved after these checks.

Note: at about 18:50 the agent asked for "access to files outside the project directory" with the path "*". I denied it; the agent explained it had used a relative path and retried with the full path inside the project.

Lesson: data facts my assistant passed on from an earlier summary must be checked at the source before they go into a config; the agent's refusal to confirm a claim was the right behaviour.

## 6 Dec 2026, Second dataset: runs 1 and 2, the critic fails two extra checks, about 18:59-19:18

Type: verification of generality; critic result.

Claim: the same command runs the agent on the 2020 and 2021 files and the critic accepts the result.

Check (run by me): `uv run python -m my_analysis run --config configs/whr_2020_2021.toml` twice (run 1 `20261206T175943Z-whr_2020_2021-b8ef8581`, run 2 `20261206T181812Z-whr_2020_2021-fedb884c`), and after each run Get-FileHash of data/derived/panel.csv for the first dataset.

Finding: in both runs the load checks passed (15/15), the core critic checks passed (10/10) and the first dataset's panel hash was unchanged (0016FAB1...1640). Run 1 failed extras A2 and A3. A3 listed seven numbers without a ledger entry (149, 153, 2, and 2015 and 2019 twice each): all came from numbers typed into the config's report text ("2015-2019", "dataset 2", "153 ... 149"). A3 exempts only the configured years. The agent reworded the three strings at my request (the agent's account of how A3 matches numbers, which I did not check against the code myself, fits this), and in run 2 A3 passed (43 numbers, 43 ledger entries). A2 failed in both runs with the same numbers: placebo Delta -0.067030 against a tolerance of 0.05, with a 95% CI [-0.142053, +0.008386] that includes 0. The status is FAIL and no report.md is written when the critic fails. The console also printed "PASS (2/5)", "all five panel years" and "UAE drop" for this two-year dataset without drops: fixed strings in the console printer (a known limit), not an analysis error.

Agent's read-only answer (from critic.py): A2 passes only if label sizes are preserved, |placebo Delta| is within the tolerance, the CI contains 0 and no replicate is empty. Here only the tolerance failed. The tolerance is a per-config key, and a comment in both configs forbids tuning it after a run.

My assistant's arithmetic (rough, from the printed intervals, not proof): the placebo standard error is about 0.038 on 262 rows against about 0.021 on the 681 rows of the first dataset, so 0.05 is about 1.3 standard errors here against about 2.4 there (about 19% against about 2% false alarms for pure noise). The check's fixed tolerance does not scale with sample size.

Fix: A3: reworded config text without typed numbers. A2: not changed for these two runs, because tuning the tolerance after seeing the result would make the check meaningless.

Lesson: the critic caught two real problems on a new dataset, one in our own text and one in its own calibration. The 2020+2021 result is not validated.

## 6 Dec 2026, Second dataset: run 3 with a loosened placebo tolerance (post-hoc extra), about 20:43-20:53

Type: post-hoc change; disclosed.

Claim: with the placebo tolerance raised from 0.05 to 0.10, the pipeline produces a report.md for the second dataset.

Check: the agent copied configs/whr_2020_2021.toml to configs/whr_2020_2021_placebo_tol.toml and changed only the tolerance (0.10), a comment explaining the change, one added limitation sentence and the panel path; it re-read both files with Select-String to confirm the original was unchanged. The agent said it could not see run 2's folder with its search tool; I confirmed with Test-Path that the folder exists (True). I ran the pipeline myself, then Get-FileHash on the first dataset's panel.csv, and a Select-String of the new report.md for "post-hoc", "replicat" and "placebo".

Finding: run id 20261206T195159Z-whr_2020_2021-57db782a: load checks 15/15, critic core 10/10, extras 4/4, status PASS, report.md written. A2 passes (placebo Delta -0.067030 against 0.10, CI [-0.142053, +0.008386] includes 0) and A3 passes (43 numbers, 43 ledger entries). All analysis numbers are identical to run 2. The first dataset's panel.csv hash is unchanged (0016FAB1...1640). The report's title says "not a replication of the earlier result", and it contains the sentence that the placebo tolerance was loosened after the original failed.

Note: this tolerance was chosen after seeing run 2 fail, which goes against the comment in the config. It keeps about the same multiple of the placebo standard error that 0.05 had on the first dataset. It is weaker evidence than a pass at the pre-set tolerance; the validation verdict for the second dataset remains the one in the previous entry. I did it only to confirm that the pipeline produces a report. The header comment of the copy still names the original config; I left it because editing the file after the run would break the link between the run id and the config hash.

Lesson: a rule set before a run protects against tuning to the result; breaking it should be rare, labelled and kept separate from the verdict.

## 6 Dec 2026, about 22:40-22:50, Final test run: tests read the wrong results folder

Type: a claim that no longer held ("48 tests pass"); found by my own re-run before submission.

Claim: the 48 tests pass, as in the last run at about 18:03.

Check (user): uv run python -m unittest discover -s tests, in the repository folder, before the first commit.

Finding: FAILED (failures=4, errors=12). test_critic.py and test_report.py each have a helper, _valid_run(), that takes the alphabetically last folder in results/ as the fixture. After the second dataset was run, that was a 2020-2021 run, so the tests compared 2015-2019 expectations with 2020-2021 files (errors such as KeyError 2020 and "row not found: India 2019"). The analysis code was not at fault: the golden-hash test and the other tests passed, and the final whr_gap outputs had not changed. The fault was in the tests, and I had taken the old "48 OK" as still true after adding runs to results/.

Fix: one condition added to each helper, so that only run folders whose name contains "-whr_gap-" are considered (done by a one-line text replacement in PowerShell, one occurrence per file, not by the agent). Re-run: Ran 48 tests, OK.

Lesson: tests that pick a fixture by "the latest folder" break when other runs are added; re-run the full test suite after any change to results/, and before submitting, not only after code changes.
