# PECHAAN 2.0 — Project Summary

*Updated 2026-11-12. First edition 2026-09-10.*

## 1. What this project is

PECHAAN 2.0 is a **worker attendance + activity/productivity monitoring system** built for factories, workshops, and warehouses. It watches normal CCTV/USB cameras (live) or a recorded video file / single image (offline "Analyse Video" module) and answers four questions for every person it sees:

1. **Who is this?** (face recognition → registered worker identity)
2. **What are they doing right now?** (posture: standing / sitting / walking / bending / lying, plus hands, tools and machine zones)
3. **Are they working or not working, and for how long?** (movement-based verdict + idle timers)
4. **What are they working on, and where?** (hand–object contact, detected tools, which machine zone they are in)

Everything runs **locally**: no cloud, no API keys, no video leaves the machine. The live-camera engine and the offline-video engine share the same underlying math, so a "working" verdict means the same thing everywhere in the app. The system is explicitly built as a **decision-support / human-review tool**, not an infallible judge. Detections are "AI-assisted estimates". A person seen on camera was *present*; whether they were *productive* is left for a human to confirm from the evidence (video, snapshot, timeline).

---

## 2. The pipeline, step by step

```
Video/Camera frame
   → Face detection + recognition (who is it?)
   → Person detection + skeleton (pose model)
   → Multi-person tracking (each person gets a stable ID across frames)
   → Per-person feature math (speed, limb movement, body proportions)
   → Posture classification (standing/sitting/walking/bending/lying)
   → Activity state machine (ACTIVE → LOW_MOVEMENT → IDLE → PROLONGED_IDLE)
   → Universal "working / not working" verdict (posture + movement rule)
   → Optional layers: hand–object contact, tool/object detection, machine-zone
     interaction, factory activity state, MediaPipe hand & holistic landmarks
   → Event logging (idle, smoking-gesture, contact, interaction episodes) + snapshots
   → Aggregated report (per person + whole video/shift)
```

### Step A — Frame sampling ("how frames are calculated")

**Offline (uploaded video).** The pipeline does not analyse every single video frame, which would be wasteful. It picks a target analysis rate (default **10 frames per second**, configurable) and computes a **stride**:

```
stride = round(source_fps / analysis_fps)
```

Only every `stride`-th frame is actually run through the AI models; the rest are simply copied through to the output video. This keeps processing fast without losing accuracy, because human movement doesn't change meaningfully within a few tens of milliseconds.

**Live cameras.** Each camera has its own reader thread that keeps **only the newest frame**, so the system never processes a backlog of old video. The camera loop handles each new frame once (about 30 fps on a normal webcam). Each heavier model then runs at its own interval:

| Model | Default interval |
|---|---|
| Body pose | every 0.15 s |
| Hand–object contact | every 1 s |
| Object/tool detection | every 1 s |
| MediaPipe landmarks | every 0.1 s |
| Re-ID | every 1 s |

Face detection runs as fast as its own thread allows.

### Step B — Detection, recognition & tracking

Each sampled frame is passed to a **pose-estimation model**: YOLOv8-pose for the offline video pipeline, YOLOX + RTMPose for the live-camera pipeline. For every person in the frame it returns:

- a bounding box (x1, y1, x2, y2)
- 17 body keypoints (nose, eyes, ears, shoulders, elbows, wrists, hips, knees, ankles), each with an (x, y) position and a confidence score

A tracker (**ByteTrack**) then links detections across frames, so the same person keeps the same ID even if they briefly overlap with someone else or turn around.

**Face recognition (live).** SCRFD finds faces and ArcFace (InsightFace `buffalo_sc`) turns each face into a 512-number "fingerprint". This is compared against every registered worker using cosine similarity. A match above the threshold (default **0.42**) names the person. A separate ByteTrack face tracker keeps the name stable between frames, and the face is linked to the body skeleton it belongs to.

---

## 3. The core formulas (feature extraction)

All formulas are **scale-normalised**: distances are divided by the person's own body size, so the numbers mean the same thing whether the person is close to the camera or far away.

| Quantity | Formula (in words) | Purpose |
|---|---|---|
| **Body scale** | height of the bounding box | normaliser for whole-body movement |
| **Torso scale** | distance between shoulder-midpoint and hip-midpoint | normaliser for limb/arm movement |
| **Body speed** | (distance moved by body-centre between frames ÷ time elapsed) ÷ body scale | "body-heights per second": how fast the whole person is moving |
| **Limb activity** | average movement of elbows+wrists between frames (with the body's own translation subtracted out) ÷ time ÷ torso scale | "torso-lengths per second": arm/hand movement *isolated from walking*, so walking doesn't get mistaken for arm work |
| **Smoothing (EMA)** | `new = α·raw + (1−α)·old`, α = 0.30 | removes frame-to-frame jitter from speed/limb signals |
| **Joint angle** | angle at a joint formed by three keypoints (e.g. hip–knee–ankle), computed via the dot-product/cosine formula | used to tell bent knees (sitting) from straight knees (standing) |
| **Torso tilt** | angle between the shoulder→hip line and vertical | 0° = fully upright, 90° = lying flat |
| **Stability radius** | standard deviation of the person's recent normalised positions | how "planted" a person is at one spot |

These six numbers (speed, limb activity, torso tilt, knee angle, aspect ratio, stability) are the raw ingredients used everywhere downstream.

---

## 4. Body-posture detection logic

Posture is decided by a strict rule ladder, evaluated in this order for every analysed frame. It uses torso tilt angle, knee angle, and the relative vertical position of hips/knees/ankles:

1. **LYING**: any one of these:

    - torso angle > 70° (near-horizontal);
    - moderately tilted (>50°) with a wide bounding box;
    - tilted (>45°) with a short vertical body-span while staying still for 2+ seconds.

    This catches lying on a bed, floor or bench.

2. **BENDING**: torso angle between ~30°–65° AND hips are above the knees.
3. **SITTING**: torso mostly upright (≤~35°) AND knees bent (<120°) AND the hip-to-ankle vertical distance is short relative to torso length.
4. **WALKING**: upright torso, straight legs (knee angle >130°), AND sustained speed above the "walking" threshold for at least 0.5 seconds.
5. **STANDING**: upright torso, straight legs (knee angle ≥150°), hips-knees-ankles in the correct vertical order.
6. If none of the pose rules match confidently (poor visibility, missing keypoints), the system **falls back to bounding-box shape** (width÷height ratio) and speed alone.

**Smoothing:** raw per-frame posture is noisy, so a `PostureSmoother` uses a **majority vote over the last 7 analysed frames** plus a **minimum "dwell time" of 0.8 seconds** before actually switching the displayed posture. This stops the label from flickering between "STANDING" and "SITTING" every frame.

---

## 5. Activity states — working, idle, prolonged idle ("the universal law")

A separate state machine tracks how long a person has been moving vs. still. It uses **hysteresis**: it takes a sustained period of movement or stillness to change state, not just one frame.

| Signal | Rule |
|---|---|
| "Moving" | body speed > stationary threshold, OR limb activity > low-activity threshold, OR walking speed reached |
| **ACTIVE** | movement sustained continuously for ≥ 0.7s |
| **LOW_MOVEMENT** | been still for ≥ 4s (after being ACTIVE) |
| **IDLE** | been still for ≥ 12s |
| **PROLONGED_IDLE** | been still for ≥ 40s |
| Track lost | if a person isn't seen again for 2s+, their track is closed |

These thresholds are config values (`config/video_analysis.yaml`) and can be tuned per site without touching code.

### The "working vs. not working" verdict — the one universal rule

This is the single rule the whole project boils "productivity" down to. It is **shared by both the live and offline engines**, so they never disagree:

```
IF posture == LYING              → NOT WORKING (always)
IF posture in {WALKING, BENDING} → WORKING (moving around / doing a task)
IF sitting/standing/unknown:
    IF body-speed or limb-activity is above a small threshold → WORKING
    ELSE IF the person has been still for 15+ seconds        → NOT WORKING
    ELSE (still, but only briefly)                           → WORKING (grace period)
```

This is intentionally **posture + movement only**: no job-role rules, no assumptions about what task someone "should" be doing. A carpenter standing still hammering shows arm movement → working. A person sitting motionless for 20 seconds → not working. The 15-second "grace period" avoids flagging someone as idle just because they paused briefly (e.g. thinking, holding a tool steady).

### Idle/prolonged-idle events & snapshots

Whenever a person enters IDLE, PROLONGED_IDLE, or LYING, an **event** starts recording (start time, average speed, posture), and a snapshot photo of that person is saved. When the state ends, the event closes.

- Blips separated by less than a configured "merge gap" (e.g. 3s) are merged into one continuous event.
- Events shorter than a minimum length (5s) are discarded as noise.

This keeps the report free of false alarms.

### Smoking-gesture estimate (separate, overlapping signal)

A **hand-to-mouth heuristic** looks for:

- a wrist near the mouth/nose;
- the elbow bent sharply (<75°);
- low body/limb movement;
- all of the above sustained for a minimum hold-fraction of frames and a minimum dwell time.

This is explicitly labelled an *estimate for human review*, because drinking, eating or a phone call can also trigger it. It runs independently of the posture/working classification: a person can be "sitting · working" and "possibly smoking" at the same time, and both are logged.

---

## 6. Factory-intelligence layers (added after the first edition)

These layers sit on top of the posture/working engine. Each one is **switched on or off in Settings → Pipeline** (no restart needed) and runs in both live and offline analysis.

### 6.1 Hand–object contact (100DOH)

A dedicated hand–object model (Faster R-CNN, ResNet-101, the "100 Days of Hands" model) looks at one worker's body crop at a time. It reports each hand (left/right) and whether it is touching nothing, itself, another person, a portable object, or a fixed object.

- **Cost control:** only one worker is checked per tick (default every 1 s). Workers currently in contact are checked more often than the rest ("hot/cold" sampling), so the cost stays flat however many people are in frame.
- **Debounce:** per-tick snapshots become **contact events**. A contact shorter than **1 s** is noise. Two contacts less than **2 s** apart are joined into one.

### 6.2 Tool & object detection (open-vocabulary)

A full-frame object detector looks for tools and PPE named in plain words ("screwdriver", "wrench", "power drill", "helmet", …). There is no fixed class list: the vocabulary is editable in Settings.

- **Models:** three interchangeable backends (YOLO-World, YOLOE, Grounding DINO). They can be compared side by side; in offline analysis, each model gets its own annotated video.
- **Defaults:** runs every 1 s, confidence threshold 0.4.
- **Who is holding it:** each object is linked to the nearest worker/hand by bounding-box centre distance.
- **Named objects:** an operator can give an object a name ("Line-2 drill"), and appearance matching re-identifies it later.

These detectors are zero-shot, i.e. not trained on factory data. Precision is lower than a custom-trained model, so results are for review.

### 6.3 Machine zones → WORKING / IDLE / WAITING

An operator draws a **polygon** around a machine directly on the live camera view, names it, and tags which tools belong to it. A worker is "in the zone" when the bottom-centre of their body box (their feet) falls inside the polygon (point-in-polygon test).

```
IF the worker is not inside any machine zone             → WAITING
IF inside a zone AND (using a relevant tool now,
                      OR did so within the last 15 s)    → WORKING
IF inside a zone with no recent tool interaction         → IDLE
```

The result is smoothed the same way as the factory states (6.4). Interactions are logged with start/end time, zone, tools and person, and appear in the reports.

### 6.4 Factory activity states (rule chain + smoothing)

All signals for a worker are fused into one feature vector: presence, pose, motion, hand contact, objects, zone and machine state. A priority-ordered rule chain then gives a single state with a confidence and the evidence behind it:

```
1. Not visible                                   → ABSENT
2. Hand in contact with an object                → VALUE_ADDED
3. Lying down                                    → IDLE
4. At a station AND the machine is active        → VALUE_ADDED
5. Walking / bending / clearly moving            → NECESSARY_NVA (needed, not value-adding)
6. No motion data available                      → UNKNOWN
7. At a station but the machine is idle          → WAITING
8. Otherwise                                     → IDLE
```

A causal **smoother** prevents flicker:

- a new state must last at least **3 s** before it is accepted;
- readings with confidence below **0.35** are ignored;
- after **5 s** with no usable reading, the state degrades to UNKNOWN;
- ABSENT applies immediately.

Closed intervals are stored in the database and feed the analytics: activity-time breakdown, station utilisation, cycle durations, bottleneck candidates (long WAITING) and interaction counts.

This runs **in addition to** the universal working/not-working verdict (section 5), not instead of it. Attendance and Daily Review still use the simple verdict.

### 6.5 MediaPipe hand & holistic landmarks

Two Google MediaPipe models run fully offline from local `.task` files (no API key). They are downloaded on demand from Settings → Models.

| Model | What it outputs | Notes |
|---|---|---|
| **Hand Landmarker** | Up to 4 hands per frame, each with 21 3-D points (wrist, knuckles, fingertips) and a Left/Right label + confidence | Best choice for multi-worker floors |
| **Holistic Landmarker** | For **one** person: 33 body points, a 478-point face mesh, and 21 points per hand | Can invent off-screen limbs on close-ups |

- **Live:** they run on their own background thread at most every 0.1 s (~6 ms hand, ~13 ms holistic on an Apple M5 Pro CPU), so they never pause the video. Results older than **0.5 s** are dropped instead of being drawn over a newer frame. A model that fails **3** times in a row is rebuilt automatically.
- **Offline:** landmarks are drawn on the annotated video and saved per sample (`mp_hands.json`, `mp_holistic.json`). The video summary gains a hand-landmark card: max hands, frames with hands, left/right counts.
- **Device:** they use the CPU by default. Apple's GPU (Metal) delegate was measured to *miss* detections, so it is opt-in only (`MP_USE_GPU`).

---

## 7. Putting it together — how the final report is built

For every analysed frame, each active person's time-slice (`dt`, the time since the last analysed frame) is added into running totals:

- Seconds spent in each **posture** (standing/sitting/walking/bending/lying/unknown)
- Seconds spent in each **activity state** (active/low-movement/idle/prolonged-idle)
- Seconds counted as **working** vs **not working** (from the universal rule)
- Seconds flagged as **possible smoking**

At the end of the video/shift, these per-person totals are summed across everyone to get:

- **Activity rate** = total working seconds ÷ (working + not-working seconds): the headline productivity percentage for the whole video.
- **Per-person summaries**: dominant posture, longest idle stretch, number of idle episodes, average movement score, final working/not-working verdict.
- A full **event list** (every idle/prolonged-idle/lying/smoking episode with start/end time and a snapshot image) for human spot-checking.
- An **annotated output video** for playback/review. It has skeletons and live labels burned into the frame ("SITTING · WORKING", "STANDING · NOT WORKING 00:23", etc.), plus hand/holistic landmarks when enabled.
- When the optional layers are on, extra artifacts:
  - `hand_object.json` and `contact_events.json` (6.1);
  - `object_detections.json`, with one JSON file and one video per extra detection model (6.2);
  - `interaction_events.json` and `work_zone_states.json` (6.3);
  - `mp_hands.json` and `mp_holistic.json` (6.5).

All of this (video, CSV timeline, JSON summary, Markdown report) is written to disk as the final artifacts of one analysis run. A single image can also be analysed instantly; it returns an annotated image with every enabled layer.

---

## 8. Live-camera reliability & performance

These rules keep the live view smooth and honest:

- **Newest frame only, processed once.** The reader thread hands each frame to the analysis loop once. Earlier, the same frame was re-processed ~10× (shown as a fake "300+ fps"), wasting CPU and causing lag.
- **Stall detection.** If a camera sends no new frame for **3 s** (a display or TV plugged in, MacBook lid closed, another app taking the camera, a USB hiccup), the feed shows **"Camera signal lost — reconnecting…"** and clears every live detection, so nothing stale is shown as current. The camera is reopened after 1 → 2 → 4 → 8 → 10 s. It used to take about 2 minutes. On macOS the camera is found again **by name** if the system renumbered the devices.
- **Heavy models on their own threads.** Face recognition, pose and MediaPipe each run on a per-camera background thread with "newest frame wins". A slow model never blocks the video; its overlay is just updated less often.
- **Resource scheduler.** Work is tiered:
  - **core:** tracking;
  - **important:** pose, hand–object, MediaPipe;
  - **optional:** re-ID, object detection, etc.

  Under high CPU/RAM/GPU load, optional work pauses first and important work only under severe load. The thresholds are adjustable in Settings.

- **One device setting for every model.** AUTO / GPU / CPU picks CUDA/TensorRT (NVIDIA), CoreML/MPS (Apple) or CPU for every model at once, without a restart.
- **Video over WebSocket.** The Live Feed receives video over a WebSocket (`/ws/stream/{id}`). Browsers allow only 6 normal connections to one server, and the old MJPEG video streams each held one open forever. With two dashboard windows (e.g. laptop + TV) those 6 ran out, and the status, hand/face and detection panels froze while the video kept playing. WebSockets don't count toward that limit.

---

## 9. Why it's designed this way (the reasoning, in one paragraph each)

- **Scale-normalised math**: dividing by body/torso size means the same thresholds work whether a worker is 3 metres or 15 metres from the camera. The numbers describe *relative* motion, not raw pixels.
- **Separating body speed from limb activity**: subtracting the body's own movement from arm/hand movement stops "walking with swinging arms" from being confused with "doing arm work while standing still". It also stops "standing still" from being confused with "no work".
- **Voting + dwell-time smoothing**: pose and gesture detection is never 100% steady frame to frame. Requiring a majority vote over a short window and a minimum time before switching prevents flickering labels and false micro-events.
- **Hysteresis state machine**: using different thresholds to *enter* vs *stay in* a state (rather than one flip-flopping threshold) stops a person being marked idle-then-active-then-idle dozens of times during one genuine pause.
- **One shared "working" rule for live + offline**: the dashboard (live cameras) and the uploaded-video reports always mean the same thing when they say "working", so numbers from both sources can be compared or combined without confusion.
- **Layers are additive, never replacements**: hand contact, tools, zones and factory states add *new* signals next to the simple verdict instead of changing it. Attendance and existing reports stay stable while richer analytics grow alongside.
- **Every model is optional and switchable**: a site can run face + pose only on a small PC, or turn everything on for a powerful workstation, from Settings and without code changes.
- **Never show stale data as live**: old landmarks, frozen frames and lost cameras are cleared or marked as "signal lost", because a confident-looking but outdated overlay is worse than none.
- **Human-in-the-loop framing**: every automated verdict comes with the evidence that produced it (snapshot, timestamp, posture, speed, contact, zone), specifically so a supervisor can confirm or overrule it. The system is built to assist judgment, not replace it.

---

## 10. Key configurable thresholds

### Posture & working verdict (from `config/video_analysis.yaml`)

| Setting | Default | Meaning |
|---|---|---|
| Analysis FPS | 10 | how many frames per second are actually analysed (offline) |
| Stationary speed | 0.08 body-heights/s | below this = "not really moving" |
| Walk speed | 0.25 body-heights/s | above this = "walking" |
| Low-activity limb | 0.12 torso-lengths/s | below this = "arms not doing much" |
| Active → Low-movement | 4s of stillness | |
| Low-movement → Idle | 12s of stillness | |
| Idle → Prolonged idle | 40s of stillness | |
| Working "grace period" | 15s | how long a still person is still counted as working |
| Posture vote window | 7 frames | smoothing window for posture flicker |
| Minimum idle event length | 5s | shorter blips are discarded as noise |
| Smoking: elbow angle / hold | < 75° / 45% of 15 frames, ≥ 2.5 s | hand-to-mouth estimate |

### Live pipeline & factory layers (from `.env` / Settings)

| Setting | Default | Meaning |
|---|---|---|
| Face match threshold | 0.42 | minimum cosine similarity to name a worker |
| Pose interval | 0.15 s | live skeleton update rate |
| Hand–object interval | 1 s | one worker checked per tick |
| Contact min / merge gap | 1 s / 2 s | contact-event debounce |
| Object detection interval / confidence | 1 s / 0.4 | tool & object detector |
| Zone interaction grace | 15 s | in zone + recent tool use still counts as WORKING |
| Factory state min segment / grace / min confidence | 3 s / 5 s / 0.35 | factory-state smoother |
| MediaPipe interval / max age | 0.1 s / 0.5 s | landmark update rate; older results dropped |
| MediaPipe max hands | 4 | hands per frame |
| Camera stall timeout | 3 s | no frames → "signal lost" + reconnect |

All of these can be retuned per factory/camera setup without changing any code.
