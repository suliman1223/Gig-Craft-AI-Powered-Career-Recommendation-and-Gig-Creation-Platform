# GigCraft AI

GigCraft AI is a career and freelance-support platform that turns a CV into a structured professional profile, recommends relevant jobs, and helps users prepare for their next career step. It combines a React web application, a Node.js/Express API, MongoDB, and a Python/FastAPI AI service.

## What it does

- **CV parsing:** Extracts profile detcils, skills, experience, education, projects, research, certifications, and languages from uploaded CVs.
- **Job recommendations:** Compares the CV with jobs in a Google Sheets data source and returns ranked matches.
- **Profile and skill overview:** Presents the extracted CV information and job-match strengths in the profile.
- **Career guidance:** Uses Gemini to generate role-focused guidance when the best job match is below 50%.
- **Gig Studio:** Uses Gemini to draft freelance gig content based on the user's extracted CV and selected skills.
- **Accounts:** Supports email/password authentication, Google sign-in, and password reset.

> **AI data notice:** CV details and career-related inputs sent to Gemini are processed by Google's Gemini API. Do not upload information unless you are comfortable with that processing.

## Architecture

```text
React frontend (:3000)
        │
        ▼
Express API (:5000) ───── MongoDB
        │
        ▼
FastAPI AI service (:8001)
  ├── CV parsing
  ├── Semantic job matching
  ├── Gemini gig generation
  └── Gemini career guidance
```

### Repository layout

```text
.
├── ai_work/                 # FastAPI AI service and Python dependencies
│   ├── parser_api.py        # CV parsing and AI HTTP endpoints
│   ├── matcher.py           # Job recommendation and semantic matching
│   ├── gig_generation.py    # Gemini-powered gig generation
│   ├── career_guidance.py   # Match-score-gated Gemini guidance
│   └── requirements.txt
├── backend/
│   └── server/              # Express API, MongoDB models, auth, and routes
├── frontend/                # React application
└── README.md
```

## Technology

| Layer | Main technologies |
|---|---|
| Frontend | React, React Router, Axios, Material UI |
| Application API | Node.js, Express, Mongoose |
| AI service | Python, FastAPI, Sentence Transformers, scikit-learn |
| Data | MongoDB, Google Sheets job feed |
| Generative AI | Google Gemini |

## Requirements

- Node.js and npm
- Python 3.10 or later
- MongoDB (local or hosted)
- A Google Gemini API key for Gig Studio and career guidance
- Internet access for the job feed and the first download of the sentence-transformer model

## Run locally

Install dependencies once:

```powershell
cd backend/server
npm install

cd ../../frontend
npm install

cd ..
python -m venv .venv
```

Activate the virtual environment and install Python dependencies:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS/Linux
# source .venv/bin/activate

python -m pip install -r ai_work/requirements.txt
```

Configure the environment files described below. Start each service in its own terminal from the repository root. Activate the Python virtual environment in each terminal that runs the AI service:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS/Linux
# source .venv/bin/activate
```

```powershell
# Terminal 1 — AI service
cd ai_work
python -m uvicorn parser_api:app --host 127.0.0.1 --port 8001
```

```powershell
# Terminal 2 — Express API
cd backend/server
npm run dev
```

```powershell
# Terminal 3 — React frontend
cd frontend
npm start
```

The app is available at `http://localhost:3000`. The Express health endpoint is `http://localhost:5000/api/health`; FastAPI's interactive API documentation is at `http://127.0.0.1:8001/docs`.

## Configuration

Create local `.env` files; do not commit credentials. Variable names below are documented for setup and do not contain real secrets.

### `backend/server/.env`

```env
PORT=5000
HOST=0.0.0.0
NODE_ENV=development
MONGO_URI=mongodb://127.0.0.1:27017/gigcraft
JWT_SECRET=replace_with_a_long_random_secret
JWT_EXPIRE=7d
FRONTEND_URL=http://localhost:3000
FASTAPI_BASE_URL=http://127.0.0.1:8001

# Optional integrations:
GOOGLE_CLIENT_ID=your_google_oauth_client_id
EMAIL_USER=your_email_address
EMAIL_PASS=your_email_app_password
CLOUDINARY_CLOUD_NAME=your_cloud_name
CLOUDINARY_API_KEY=your_cloudinary_api_key
CLOUDINARY_API_SECRET=your_cloudinary_api_secret
```

`MONGO_URI` and `JWT_SECRET` are needed for the Express API. Google sign-in requires a matching Google OAuth client ID in both the backend and frontend configuration. Email settings are used for email delivery, and Cloudinary settings enable profile image uploads.

### `ai_work/.env`

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash

# Optional job-feed configuration:
GOOGLE_SHEET_ID=your_public_google_sheet_id
GOOGLE_SHEET_RANGE=gid=0
```

The AI service currently has a built-in Google Sheets source if `GOOGLE_SHEET_ID` is not set. A custom job sheet must be publicly readable by the service and use the column layout expected by `ai_work/matcher.py`. The `GOOGLE_SHEET_RANGE` value can select a sheet tab by its `gid`.

### `frontend/.env` (optional)

```env
REACT_APP_API_URL=http://localhost:5000/api
REACT_APP_GOOGLE_CLIENT_ID=your_google_oauth_client_id
```

If `REACT_APP_API_URL` is omitted, the frontend uses port `5000` on the current hostname. Restart the relevant service after changing environment variables.

## Main API routes

### Express API

All application API routes are under `/api`.

| Route | Purpose |
|---|---|
| `GET /api/health` | Check that the Express API is running |
| `/api/auth` | Signup, login, Google login, current user, logout, and password reset |
| `/api/resume/profile` | Read the authenticated user's profile and CV |
| `/api/resume/profile-image` | Upload a profile image |
| `/api/resume/upload` | Upload a CV |
| `/api/resume/extract` | Parse a CV and create recommendations |
| `/api/resume/jobs/recommend` | Get job recommendations for the saved CV |
| `/api/resume/gig/generate` | Generate Gig Studio content |
| `/api/resume/career-guidance` | Request career guidance |

### FastAPI AI service

| Route | Purpose |
|---|---|
| `POST /parse_resume` | Validate and parse an uploaded PDF or DOCX CV |
| `POST /match_jobs_engine` | Rank available jobs against a structured CV |
| `POST /generate_gig` | Generate a gig draft using Gemini |
| `POST /career_guidance` | Generate guidance for a target role when the match is below 50% |
| `/docs` | Interactive OpenAPI documentation |

## How matching works

The recommendation service combines semantic similarity between the CV and job content with evidence from skills extracted from the CV. Company and location are not used as match evidence. Matched-skill results are based on CV skills that are also found in the job information; a job with no shared extracted skills is score-limited. Only jobs scoring at least 40% are returned, so weak semantic similarities are not presented as recommendations. If the submitted profile is empty, the service returns no recommendations instead of substituting another saved resume.

The service loads the `all-MiniLM-L6-v2` Sentence Transformer model and caches the Google Sheets job data in memory. The cache refreshes periodically while the service is running.

## CV upload flow

1. The user uploads a CV from the Dashboard.
2. The Express API forwards the file to the FastAPI parsing endpoint.
3. The AI service checks for CV structure (at least two core sections) and a CV heading or contact detail before extracting sections. Non-CV documents are rejected.
4. The Express API stores the structured resume in MongoDB.
5. The matcher ranks available jobs and the dashboard/profile show the results.
6. Career guidance is requested only when the best match is below 50%; Gig Studio uses Gemini to draft gig content.

## Security and operations

- Keep `.env` files, API keys, database URLs, OAuth secrets, and email credentials private.
- Use strong, unique secrets and HTTPS-backed service URLs in production.
- Restrict CORS origins and configure secure cookies for the production domains.
- Protect the Google Sheets job feed from unintended edits; only publish the data needed for recommendations.
- Avoid uploading sensitive CVs to third-party AI services unless users have been informed and have consented.
- The default development ports are frontend `3000`, Express `5000`, and FastAPI `8001`. Set `FASTAPI_BASE_URL` if the AI service runs elsewhere.
