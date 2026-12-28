# IELTS Practice API Specification (All 4 Parts)

Unified JWT-protected JSON API covering all 4 IELTS practice parts:
- **Part 1 · Interview** (Speaking)
- **Part 2 · Discussion** (Speaking)
- **Part 3 · Reading** (Single-passage practice mode with explanations)
- **Part 4 · Listening** (MP3 audio synthesized via local Piper TTS, 10 questions, transcript on review)

---

## 1. Authentication

All endpoints require a JWT Bearer token (see `TOKEN_AUTH.md` / `/api/login` / `/api/refresh`):

```http
Authorization: Bearer <access_token>
```

All responses include `Cache-Control: no-store` (and `private` for user-scoped endpoints). Missing/expired tokens return `401 Unauthorized`.

---

## 2. Overview Endpoint

### `GET /api/ielts/parts`
Returns a summary of all 4 IELTS parts and current test IDs for the authenticated user.

```json
{
  "test_id": 0,
  "listening_test_id": 0,
  "parts": [
    {"part": 1, "key": "interview", "title": "Interview", "practiced": 1, "total": 2, "endpoint": "/api/ielts/speaking?part=1"},
    {"part": 2, "key": "discussion", "title": "Discussion", "practiced": 0, "total": 2, "endpoint": "/api/ielts/speaking?part=2"},
    {"part": 3, "key": "reading", "title": "Reading", "passages": 3, "endpoint": "/api/ielts/reading"},
    {"part": 4, "key": "listening", "title": "Listening", "total_questions": 10, "audio_ready": true, "endpoint": "/api/ielts/listening"}
  ]
}
```

---

## 3. Parts 1 & 2 · Speaking (Interview & Discussion)

### 3.1 `GET /api/ielts/speaking`
Fetch prompts and the user's latest saved attempt/feedback for Part 1 (Interview) and/or Part 2 (Discussion).

- **Query Parameters**:
  - `part` *(optional)*: `"1"` (Interview) or `"2"` (Discussion). Omit to return both.
  - `test_id` *(optional, integer `>= 0`)*: `0` for built-in default or an owned `IeltsTest.id`. Omit for latest test.

#### Response (`200 OK`)
```json
{
  "test_id": 0,
  "parts": [
    {
      "part": 1,
      "key": "interview",
      "title": "Interview",
      "prompts": [
        {
          "prompt_key": "public-space-interview",
          "part": 1,
          "title": "Places you visit",
          "question": "What public place near your home do you visit most often, and what do you usually do there?",
          "cues": [],
          "attempt": {
            "id": 12,
            "answer": "I usually visit the park near my home...",
            "feedback": {
              "relevance": "...",
              "coherence": "...",
              "vocabulary": "...",
              "grammar": "...",
              "sample": "..."
            }
          }
        }
      ]
    }
  ]
}
```
*(When not yet practiced, `attempt` is `null`. When AI feedback was unavailable, `attempt.feedback` is `null`.)*

### 3.2 `POST /api/ielts/speaking/answer`
Submit a typed answer (1–3,000 characters) and receive AI feedback.

- **Request JSON**:
```json
{
  "prompt_key": "public-space-interview",
  "answer": "I visit the riverfront park near my home every weekend..."
}
```
- **Response (`200 OK`)**: `{"prompt_key": "...", "attempt": {"id": 12, "answer": "...", "feedback": {...} | null}}`
- **Errors**: `400` (invalid body or answer length), `404` (unknown or unowned `prompt_key`).

### 3.3 `POST /api/ielts/speaking/feedback`
Retry AI feedback for an owned attempt whose `feedback` is `null`.

- **Request JSON**: `{"attempt_id": 12}`
- **Response (`200 OK`)**: `{"prompt_key": "...", "attempt": {"id": 12, "answer": "...", "feedback": {...} | null}}`
- **Errors**: `400` (invalid `attempt_id`), `404` (not found or belongs to another user).

---

## 4. Part 3 · Reading

*(Full details in `IELTS_READING_API.md`. Generating a new Reading test also generates new Speaking Parts 1 & 2 under the same `test_id`.)*

- **`GET /api/ielts/reading?passage=1&mode=practice&test_id=0`**: Returns one passage (`1`, `2`, or `3`), `time_limit_seconds: 1200`, questions (`q1..q13` / `q14..q26` / `q27..q40`), without answer keys.
- **`POST /api/ielts/reading/check`**: Body `{"test_id": 0, "passage": 1, "mode": "practice", "answers": {"q1": "TRUE", ...}}`. Returns `score`, per-item `answer`, `correct_answer`, `explanation`, and `correct`.
- **`POST /api/ielts/reading/generate`**: Body `{"test_id": 0, "mode": "manual" | "poll", "passage": 1}`. Returns `202 {"status": "pending"}`, `200 {"status": "ready", ...}`, or `200 {"status": "failed"}`.

---

## 5. Part 4 · Listening

### 5.1 `GET /api/ielts/listening`
Fetch the user's latest (or specified) listening test without answer keys (includes `transcript` so clients can offer a toggleable "Show transcript" button).

- **Query Parameters**:
  - `test_id` *(optional, integer `>= 0`)*: `0` for built-in default or an owned `IeltsListeningTest.id`.
- **Notes**: `duration` is `number | null` (seconds for AI-generated tests; `null` for the built-in `test_id: 0`).

#### Response (`200 OK`)
```json
{
  "test_id": 0,
  "title": "Booking a weekend bicycle repair workshop",
  "part": 1,
  "total_questions": 10,
  "audio_ready": true,
  "audio_url": "/api/ielts/listening/audio/0",
  "duration": null,
  "piper_available": true,
  "tasks": [
    {
      "instruction": "Complete each note with ONE WORD AND/OR A NUMBER from the recording.",
      "first_question": 1,
      "last_question": 6,
      "items": [
        {
          "number": 1,
          "name": "lq1",
          "prompt": "Workshop date: Saturday, ___ May",
          "input_type": "text",
          "choices": []
        }
      ]
    },
    {
      "instruction": "Choose the correct letter, A, B, or C.",
      "first_question": 7,
      "last_question": 10,
      "items": [
        {
          "number": 7,
          "name": "lq7",
          "prompt": "What is covered during the first hour of the workshop?",
          "input_type": "choice",
          "choices": [
            {"value": "A", "label": "Adjusting bicycle gears"},
            {"value": "B", "label": "Fixing punctures and checking tyres"},
            {"value": "C", "label": "Replacing brake cables"}
          ]
        }
      ]
    }
  ]
}
```

### 5.2 `GET /api/ielts/listening/audio/<test_id>`
Streams the MP3 recording (`Content-Type: audio/mpeg`, supports HTTP `Range` requests for seeking). Requires `Authorization: Bearer <access_token>`.

- **Errors**: `401` (unauthorized), `404` (audio not generated yet, or `test_id` belongs to another user).

### 5.3 `POST /api/ielts/listening/check`
Grade submitted listening answers (`lq1`–`lq10`) and reveal explanations + full transcript.

- **Request JSON**:
```json
{
  "test_id": 0,
  "answers": {
    "lq1": "14",
    "lq2": "9:30",
    "lq7": "B"
  }
}
```
- **Response (`200 OK`)**: Same structure as `GET /api/ielts/listening`, plus:
  - `score`: integer (`0..10`)
  - Each item includes `answer`, `correct_answer`, `explanation`, `correct`
  - `transcript`: `[{"speaker": "Amy", "text": "..."}, ...]` (or `Speaker A` / `Speaker B` for AI-generated tests)

### 5.4 `POST /api/ielts/listening/generate`
Generate a new AI listening test + MP3, or synthesize missing audio for an existing test.

- **Request JSON**:
```json
{
  "test_id": 0,
  "mode": "manual"
}
```
  - `mode`:
    - `"manual"` / `"poll"`: Generate a brand-new listening test + MP3 and poll status.
    - `"prepare_audio"` / `"poll_audio"`: Synthesize missing MP3 for `test_id` (e.g. when `audio_ready` is `false`) and poll status.
- **Responses**:
  - `202 Accepted`: `{"status": "pending"}` (poll again in ~5 seconds using `"poll"` or `"poll_audio"`).
  - `200 OK`: `{"status": "ready", ...listening payload...}`
  - `200 OK`: `{"status": "failed"}` or `{"status": "unavailable"}` (Piper converter not configured on server).
