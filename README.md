# Akyrux.BoT — Permissioned Human-Agent Collaboration

Built for **Resurrect 2026 (Statement 3: Human-Agent Interaction)**.

**Akyrux.BoT** replaces prompt-and-wait AI workflows with **Permissioned Collaboration**: a **Research Agent** and a **Developer Agent** (both powered by the official `google-genai` SDK) communicate through structured, backend-enforced approval gates where every action is proposed to the user before execution.

---

## Key Capabilities

- **Two Permissioned Gemini Agents:** Research Agent (clarifies goals, conducts grounded search, writes requirements brief, reviews output) and Developer Agent (reads brief, asks Research questions, proposes build plan, writes versioned files, revises on feedback).
- **Backend-Enforced Permission Gate:** `proposed -> approved / edited / rejected -> executed -> logged`. No executor runs without a matching `approvalId` and SHA-256 content hash lock.
- **Beyond Prompt-and-Wait:** Up to 3 independent pending proposals decidable in any order; pending approvals block only `depends_on` actions; edit/reject marks dependents stale; steering cancels outdated pending proposals; file versioning with confirmed Undo; Pause / Step / Stop controls.
- **Trust & Transparency:** Every finding and file links to its agent, sources, approval ID, user edits, and timestamp. Confidence is shown explicitly as the agent's own estimate. Findings without verified search grounding or user-supplied sources are labeled `unverified`.
- **Sandboxed Preview:** Generated HTML/CSS/JS runs inside `<iframe sandbox="allow-scripts">` (never on the server and without `allow-same-origin`).
- **Baseline & Evaluation Suite:** Side-by-side single-Gemini Baseline mode, counterbalanced Test Mode with matched tasks (`study/tasks_and_checklists.md`) and planted errors (`study/planted_errors.json`), post-task ratings (Trust, Control, NASA-TLX), CSV log exporter (`scripts/export_logs.py`), and statistical analyzer (`scripts/analyze_study.py`).

---

## Firebase Setup (Free Spark Plan — No Cloud Storage Required)

1. Go to the [Firebase Console](https://console.firebase.google.com/) and create a project.
2. **Enable Authentication:**
   - Open **Build -> Authentication -> Sign-in method**.
   - Enable **Email/Password**.
3. **Create Cloud Firestore:**
   - Open **Build -> Firestore Database -> Create database** (Production mode).
   - Deploy the security rules from `firestore.rules`:
     ```sh
     firebase deploy --only firestore:rules
     ```
   - Users can read only their own `users/{uid}` and subcollections, and edit only their own profile (never storing passwords). Only the Flask backend (`firebase-admin`) writes projects, messages, actions, files, and metrics. Files over 800 KB are automatically chunked under `files/{fileId}/chunks/*` to stay well below the 1 MiB document limit.
4. **Generate Service Account Key (Server Only):**
   - Open **Project Settings -> Service accounts -> Generate new private key**.
   - Save the JSON file locally at `backend/secrets/serviceAccountKey.json` (this path is gitignored — **never commit it**).
5. **Register Web App (Frontend Auth):**
   - Open **Project Settings -> Your apps -> Add app (Web)** and copy the Firebase config values.

---

## Environment Configuration

1. Copy `.env.example` to `.env` in the repo root and fill in your secrets:
   ```env
   FLASK_ENV=development
   PORT=5000
   CORS_ORIGIN=http://localhost:5173
   GEMINI_API_KEY=your-gemini-api-key
   GEMINI_MODEL=gemini-3.8-flash
   FIREBASE_SERVICE_ACCOUNT_PATH=./backend/secrets/serviceAccountKey.json
   FIREBASE_PROJECT_ID=your-firebase-project-id
   ```
2. Copy the `VITE_*` variables into `frontend/.env.local`:
   ```env
   VITE_API_BASE_URL=http://localhost:5000
   VITE_FIREBASE_API_KEY=your-firebase-web-api-key
   VITE_FIREBASE_AUTH_DOMAIN=your-project.firebaseapp.com
   VITE_FIREBASE_PROJECT_ID=your-firebase-project-id
   VITE_FIREBASE_APP_ID=your-firebase-app-id
   ```

---

## Running Locally

### Backend (Python + Flask)
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python backend\app.py
```

### Frontend (React + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## Running Tests & Study Scripts

```powershell
# Backend test suite (Auth, Rules, Permissions, Agent Behaviour Rules, SSE/API, Baseline/Eval)
backend\.venv\Scripts\python -m pytest backend\tests -v

# Frontend test suite & production build
cd frontend
npm test
npm run build
```

### Export & Analyze Study Logs
```powershell
# Export all Firestore participant logs & blinded deliverables
backend\.venv\Scripts\python scripts\export_logs.py --out study_exports

# Compute Wilcoxon signed-rank test, 95% bootstrap CI, and MET/NOT MET targets
backend\.venv\Scripts\python scripts\analyze_study.py study_exports\study_sessions_summary.csv
```

---

## Hackathon Demo Script (3 Minutes)

1. **Landing (`/`):** Show the `Akyrux.BoT` headline, two-agent architecture graphic, and click **Software Development** to prefill a goal.
2. **Auth (`/signup` -> `/login`):** Sign up (or log in), demonstrating Firebase Auth and protected route redirect back to `/console`.
3. **Permissioned Collaboration (`/console`):**
   - Click **Start** (note: Start only generates the first proposal; nothing executes yet).
   - Inspect the Research Agent approval card: agent, action, exact payload, reason, self-estimated confidence, and **Why?**.
   - **Reject** one proposal with a reason (e.g., *"Add wheelchair accessibility statement"*) and watch the agent adapt without repeating the rejected hash.
   - **Approve** the next proposals and inspect independent non-blocking proposals.
   - Send a **Steering** message mid-run to cancel outdated pending proposals.
   - View **Deliverable** (sandboxed iframe preview, version history, confirmed **Undo**), **Shared Knowledge** (provenance + `unverified` labels), and **Evaluation** (real logged tokens & actions; `"Not enough data"` until paired data exists).
4. **History & Baseline:** Log out, log back in, reopen the project from `/history`, and contrast with **Baseline** single-Gemini prompt-and-wait mode.
