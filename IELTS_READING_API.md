# IELTS Reading API Specification

JSON API exposing the IELTS Academic Reading single-passage practice mode (choose Passage 1, 2, or 3; 20-minute timer), answer grading with explanations, and on-demand AI test generation.

---

## 1. Authentication

All endpoints require a valid JWT access token in the `Authorization` header (same auth flow as `TOKEN_AUTH.md` / `/api/login` and `/api/refresh`):

```http
Authorization: Bearer <access_token>
```

| Status | Body | Meaning |
| --- | --- | --- |
| `401 Unauthorized` | `{"error": "Missing Authorization header"}` or `{"error": "Invalid or expired access token"}` | Missing, malformed, or expired Bearer token. Refresh via `POST /api/refresh`. |

---

## 2. Data Model

### Test Identifier (`test_id`)
- `0`: Built-in default IELTS Academic Reading test.
- `> 0`: Per-user AI-generated `IeltsTest.id` owned by the authenticated user. Accessing another user's or an incomplete `test_id` returns `404`.

### Passage & Task Structure
Each request returns **one selected passage** (`passage`: `1`, `2`, or `3`, default `1`) in `"practice"` mode (`time_limit_seconds: 1200`).

```json
{
  "test_id": 0,
  "mode": "practice",
  "time_limit_seconds": 1200,
  "total_questions": 13,
  "passages": [
    {
      "number": 1,
      "title": "The second life of a swimming pool",
      "paragraphs": [
        "When the last swimmer climbed out of Northbridge Baths...",
        "The gardener, May Ellis, had been trying to find space..."
      ],
      "tasks": [
        {
          "instruction": "Choose TRUE if the statement agrees with the passage, FALSE if it contradicts it, or NOT GIVEN if there is insufficient information.",
          "first_question": 1,
          "last_question": 6,
          "items": [
            {
              "number": 1,
              "name": "q1",
              "prompt": "The replacement swimming pool was already in use when the old baths closed.",
              "input_type": "choice",
              "choices": [
                {"value": "TRUE", "label": "TRUE"},
                {"value": "FALSE", "label": "FALSE"},
                {"value": "NOT GIVEN", "label": "NOT GIVEN"}
              ]
            }
          ]
        },
        {
          "instruction": "Complete each sentence with ONE WORD ONLY from the passage.",
          "first_question": 7,
          "last_question": 13,
          "items": [
            {
              "number": 7,
              "name": "q7",
              "prompt": "A tunnel containing electrical ___ made it unsafe to drill into the pool.",
              "input_type": "text",
              "choices": []
            }
          ]
        }
      ]
    }
  ]
}
```

### Question Input Types (`input_type`)
- `"choice"`: Render a selector / radio group using `choices`.
  - Submit `choice.value` (e.g., `"TRUE"`, `"FALSE"`, `"NOT GIVEN"`, `"YES"`, `"NO"`, `"A"`–`"H"`, or `"A"`–`"D"`).
  - For multiple-choice questions (`A`–`D`), `choice.label` contains the full option text while `choice.value` is the letter (`"A"`, `"B"`, `"C"`, `"D"`).
  - For TRUE/FALSE/NOT GIVEN, YES/NO/NOT GIVEN, and paragraph matching (`A`–`H`), `choice.value === choice.label`.
- `"text"`: Render a single-line text input (`maxlength: 80`, no spellcheck/autocorrect). Submit the typed word.

---

## 3. Endpoints

### 3.1 Get Reading Test
Fetch the user's latest IELTS reading test (or a specific test by `test_id`) **without** answer keys.

- **Method & Path**: `GET /api/ielts/reading`
- **Query Parameters**:
  - `test_id` *(optional, integer `>= 0`)*: Specific test to load (`0` for the built-in default test, or an owned generated test ID). When omitted, returns the user's latest generated test, or `test_id: 0` if none exists.
  - `passage` *(optional, integer `1`–`3`, default `1`)*: Which passage to practice.
  - `mode` *(optional, string, default `"practice"`)*: Must be `"practice"`.

#### Success Response (`200 OK`)
Returns the Reading Test object shown in [Section 2](#2-data-model). Answer keys are never included.

#### Error Responses
| Status | Body | Reason |
| --- | --- | --- |
| `400 Bad Request` | `{"error": "Invalid test_id"}` | `test_id` is not a valid non-negative 32-bit integer. |
| `401 Unauthorized` | `{"error": "..."}` | Missing or invalid JWT token. |
| `404 Not Found` | `{"error": "IELTS reading test not found"}` | `test_id` does not exist, is still generating, or belongs to another user. |

---

### 3.2 Submit & Check Answers
Grade the user's answers on the server and return the score plus per-question feedback and correct answers.

- **Method & Path**: `POST /api/ielts/reading/check`
- **Headers**:
  - `Authorization: Bearer <access_token>`
  - `Content-Type: application/json`
- **Request Body**:
```json
{
  "test_id": 0,
  "answers": {
    "q1": "TRUE",
    "q2": "FALSE",
    "q7": "cables"
  }
}
```
  - `test_id` *(optional, integer `>= 0`)*: The test ID being graded. **Recommended**: always send the `test_id` received from `GET /api/ielts/reading` so grading matches the exact test displayed on screen even if a new test is generated in the meantime. If omitted or `null`, grades against the user's latest test.
  - `answers` *(required, object)*: Map of question `name` (`"q1"`..`"q40"`) to string answer (or `null`/omitted for unanswered). Matching is case-insensitive and trims leading/trailing whitespace; values are truncated to 80 characters.

#### Success Response (`200 OK`)
Same structure as `GET /api/ielts/reading`, plus top-level `score` and grading fields on every item (`answer`, `correct_answer`, `explanation`, `correct`):

```json
{
  "test_id": 0,
  "mode": "practice",
  "time_limit_seconds": 1200,
  "total_questions": 13,
  "score": 10,
  "passages": [
    {
      "number": 1,
      "title": "The second life of a swimming pool",
      "paragraphs": ["..."],
      "tasks": [
        {
          "instruction": "...",
          "first_question": 1,
          "last_question": 6,
          "items": [
            {
              "number": 1,
              "name": "q1",
              "prompt": "The replacement swimming pool was already in use when the old baths closed.",
              "input_type": "choice",
              "choices": [
                {"value": "TRUE", "label": "TRUE"},
                {"value": "FALSE", "label": "FALSE"},
                {"value": "NOT GIVEN", "label": "NOT GIVEN"}
              ],
              "answer": "TRUE",
              "correct_answer": "TRUE",
              "correct": true
            }
          ]
        }
      ]
    }
  ]
}
```

#### Error Responses
| Status | Body | Reason |
| --- | --- | --- |
| `400 Bad Request` | `{"error": "Request body must be a JSON object"}` | Invalid or non-object JSON body. |
| `400 Bad Request` | `{"error": "answers must be a JSON object"}` | Missing or non-object `answers`. |
| `400 Bad Request` | `{"error": "Each answer must be a string"}` | Any value in `answers` is not a string or `null`. |
| `400 Bad Request` | `{"error": "Invalid test_id"}` | `test_id` is not a valid non-negative 32-bit integer. |
| `401 Unauthorized` | `{"error": "..."}` | Missing or invalid JWT token. |
| `404 Not Found` | `{"error": "IELTS reading test not found"}` | `test_id` does not exist or belongs to another user. |

---

### 3.3 Generate / Poll New Reading Test
Trigger background AI generation of a new IELTS practice test for the user, or poll for completion.

- **Method & Path**: `POST /api/ielts/reading/generate`
- **Headers**:
  - `Authorization: Bearer <access_token>`
  - `Content-Type: application/json`
- **Request Body**:
```json
{
  "test_id": 0,
  "mode": "manual"
}
```
  - `test_id` *(required, integer `>= 0`)*: The `test_id` currently displayed in the client.
  - `mode` *(optional, string, default `"manual"`)*:
    - `"manual"`: Starts generation if no newer test exists or is in progress.
    - `"poll"`: Checks status without starting a new generation job.

#### Responses
| Status | Body | Meaning |
| --- | --- | --- |
| `202 Accepted` | `{"status": "pending"}` | Generation is running in the background. Poll again in ~5 seconds with `mode: "poll"` and the same `test_id`. |
| `200 OK` | `{"status": "ready", "test_id": 12, "mode": "practice", "time_limit_seconds": 1200, "total_questions": 13, "passages": [...]}` | A new test is ready; selected passage payload is included. |
| `200 OK` | `{"status": "failed"}` | Generation failed or timed out; the user's previous test remains available. Retry with `mode: "manual"`. |
| `400 Bad Request` | `{"error": "..."}` | Invalid JSON body, `mode`, or `test_id`. |
| `401 Unauthorized` | `{"error": "..."}` | Missing or invalid JWT token. |

---

## 4. Client Integration Guide

1. **Load test**: Call `GET /api/ielts/reading`. Store `test_id` alongside any local draft answers and countdown deadline (`Date.now() + time_limit_seconds * 1000`).
2. **Render passages**: Iterate `passages` (`1..3`), displaying `paragraphs` and each task's `instruction` + `items`. Use `input_type` (`"choice"` vs `"text"`) to choose the input control.
3. **Timer & Submit**: When the user submits (or the 60-minute timer expires), call `POST /api/ielts/reading/check` with `{test_id, answers}`. Render `score / total_questions` and per-question `correct`, `answer`, and `correct_answer`.
4. **Retake**: Clear local answers and re-render the ungraded test (or call `GET /api/ielts/reading?test_id=<test_id>`).
5. **New test**: Call `POST /api/ielts/reading/generate` with `{test_id, mode: "manual"}`. While receiving `202 {"status": "pending"}`, poll every 5 seconds with `{test_id, mode: "poll"}` until `status` is `"ready"` or `"failed"`.
