BASKETBALL ALL NET AI - RECORDING AND LABELING PROTOCOL
=======================================================

Purpose: build manual ground truth so pipeline accuracy can be measured honestly.
Nothing the pipeline outputs is ground truth. Only rows you label by hand
(label_source = manual_label) count.


1. RECORDING (owner data collection)
------------------------------------
Per session: 10-15 minutes, 40+ shots, net present when possible.

Cover over time:
  - Camera positions: side / wing (primary), behind the shooter, baseline, elevated.
  - Orientation: landscape and portrait.
  - Frame rate: 60 fps preferred; some 30 fps sessions.
  - At least 3 courts (indoor and outdoor), 3 shooters, different lighting.

Write down for every session: camera position, orientation, fps, court, shooter,
and that the shooter (or a parent, for minors) consented to the recording being
used for evaluation.

Keep the phone fixed (tripod or wedge) for the whole session. Keep the rim and
the full ball flight in frame.


2. PREPARE THE VIDEO
--------------------
Phone video is often variable frame rate. Frame numbers are only trustworthy
on constant-frame-rate files. Re-encode first (ffmpeg must be installed):

    ffmpeg -i input.mp4 -fps_mode cfr -r 60 -c:v libx264 -crf 18 -c:a copy court1_2026-12-20.mp4

(use -r 30 for 30 fps recordings; older ffmpeg builds use -vsync cfr instead
of -fps_mode cfr). Label and run the pipeline on the SAME
re-encoded file. The labeling page hashes the file (sha256) and the evaluation
refuses to compare labels against a pipeline run of a different file.

Put videos in videos/ (or Not required/ or data/) so the labeling page lists
them. Video files are gitignored.


3. BLIND PASS (attempt recall) - do this first
---------------------------------------------
    .\.venv\Scripts\streamlit.exe run scripts\label_app.py

  - Pick the video, set a session id (letters, digits, _ or -) and your name.
  - Leave "Show pipeline output" UNTICKED. Do not open the pipeline's session
    folder, annotated video or review clips before this pass is finished.
  - Scrub through the whole video. For every real shot attempt:
      * Release = last frame the ball is in contact with the hand.
        Click "Mark release here".
      * Rim crossing = first frame the ball reaches the rim plane (top of the
        rim). Click "Mark rim crossing here". Leave it empty if never visible
        (airball out of frame, rim hidden).
      * Outcome:
          make              ball clearly goes through the hoop
          miss              ball clearly does not go through
          not_determinable  you cannot tell from the video (ball or rim hidden,
                            motion blur, ball leaves frame). Never guess.
      * Shot type: swish, rim_in, bank, rim_out, airball, blocked, or unknown.
      * Net present, camera position, orientation (session-wide; set once).
      * Save label.
  - Also label obvious non-attempts the pipeline might confuse with shots
    (pump fakes, passes, tips) with "no - not an attempt" and a release-like
    frame; they are kept for reference and do not count as attempts.

Optional alternative tool: Label Studio with labeling/label_studio_config.xml
(one "attempt" timeline region from release to rim crossing). There is no
converter to attempts.csv yet.


4. RUN THE PIPELINE AND MAP IT
------------------------------
    .\.venv\Scripts\python.exe scripts\run_pipeline.py videos\court1_2026-12-20.mp4 --hoop x1,y1,x2,y2

Without --hoop there is no confirmed hoop and every outcome is uncertain (same
as the app before hoop confirmation). Find the hoop box once per session from
a frame in the labeling page or the app's setup preview.

Then, in the labeling page sidebar, set "Pipeline session folder" to the
printed folder (e.g. sessions/session_20261220_101500) and click Save mapping.
This writes labels/<session_id>/meta.json and does not reveal predictions.


5. OPTIONAL CONFIRM PASS (not blind)
------------------------------------
Only after the blind pass, tick "Show pipeline output" to jump to predicted
attempts and fix labels you missed. Labels saved with it ticked are tagged
"[pipeline output shown]" in notes so they can be separated later.

Double-label about 10% of attempts by a second person when possible (store
in a separate labels folder) to measure agreement.


6. SPLITS - freeze the test set BEFORE tuning anything
-------------------------------------------------------
Split by session, never by attempt or frame.

    .\.venv\Scripts\python.exe scripts\splits.py assign court1_2026-12-20 test
    .\.venv\Scripts\python.exe scripts\splits.py list
    .\.venv\Scripts\python.exe scripts\splits.py freeze

After freezing, no session can enter or leave the test split. Train/val may
still grow. Prefer recording new test sessions after thresholds are frozen.


7. EVALUATE
-----------
    .\.venv\Scripts\python.exe scripts\evaluate.py --labels labels --split test

Writes validation/generated/eval_<timestamp>.json (+ _rows.csv) and prints a
summary. Every number comes with n, the session list, the split, metric
definitions and the uncertainty policy. "uncertain" is never counted as a
miss. Phase 1 baseline target: at least 5 labeled sessions / about 100
attempts. No accuracy claim outside the team before the Phase 10 evidence gate
(about 500 decided attempts from 25+ sessions, 3+ courts, 3+ shooters).


FILE FORMAT: labels/<session_id>/attempts.csv
---------------------------------------------
attempt_id, video_file, video_sha256, release_frame, rim_cross_frame,
release_time_s, rim_cross_time_s, is_attempt (1/0),
outcome_label (make|miss|not_determinable), shot_type
(swish|rim_in|bank|rim_out|airball|blocked|unknown), net_present (1/0/blank),
camera_position (side|wing|behind_shooter|baseline|front|elevated|other),
orientation (landscape|portrait), fps, labeler, label_source (manual_label),
notes

Frames are 0-based, matching the pipeline. Blank means unknown (never 0).
