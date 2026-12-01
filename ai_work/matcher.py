import os
import re
import time
import threading
from typing import List, Dict, Any
from fastapi import APIRouter
from pydantic import BaseModel
import pandas as pd
import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
from dotenv import load_dotenv

load_dotenv()

# Define the router connection link
router = APIRouter()

print("Loading Sentence-Transformer model into system cache...")
model = SentenceTransformer("all-MiniLM-L6-v2")

#  GOOGLE SHEET INTEGRATION CONFIGURATION

HARDCODED_SHEET_ID = "1aCCYjy4DiISF1rp3IYDXg7bKPRx-yTgXKI7TN0ILsPk"

raw_sheet_id = os.getenv("GOOGLE_SHEET_ID", "").strip()
if not raw_sheet_id or raw_sheet_id == "":
    raw_sheet_id = HARDCODED_SHEET_ID

# Safely extract the alphanumeric ID if the entire browser URL was accidentally pasted
if "docs.google.com" in raw_sheet_id:
    parts = raw_sheet_id.split("/d/")
    if len(parts) > 1:
        sheet_id = parts[1].split("/")[0]
    else:
        sheet_id = raw_sheet_id
else:
    sheet_id = raw_sheet_id

sheet_range = os.getenv("GOOGLE_SHEET_RANGE", "").strip()

# Construct verified export target endpoint.
# Google Sheets export accepts a numeric gid, not a range like "Sheet1!A1:P100".
# If the configured range is invalid, fall back to the first sheet instead of crashing startup.
if not sheet_id or sheet_id == "PASTE_YOUR_ACTUAL_SHEET_ID_HERE":
    print("CRITICAL SYSTEM ERROR: Google Sheet ID is blank! Please populate HARDCODED_SHEET_ID.")
    sheet_url = ""
else:
    sheet_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv"
    if sheet_range:
        normalized_range = sheet_range.strip().lower()
        gid_value = None
        if normalized_range.startswith("gid="):
            gid_match = re.search(r"(\d+)", normalized_range)
            if gid_match:
                gid_value = gid_match.group(1)
        else:
            digits_only = re.sub(r"\D", "", sheet_range)
            if digits_only:
                gid_value = digits_only

        if gid_value:
            sheet_url += f"&gid={gid_value}"
        else:
            print(f"Warning: ignored invalid GOOGLE_SHEET_RANGE '{sheet_range}'. Falling back to the first sheet.")

print(f"Target Data Link Formatted: {sheet_url}")


GLOBAL_CACHE = {
    "df": None,
    "X_train": None,
    "last_updated": 0,
    "title_col": "",
    "desc_col": "",
    "company_col": None,
    "location_col": None,
    "link_col": None,
    "exp_col": None
}
CACHE_LOCK = threading.Lock()
CACHE_TTL_SECONDS = 300 
MIN_RECOMMENDATION_SCORE = 40

class ResumePayload(BaseModel):
    skills: List[Any] = []
    education: List[str] = []
    experience: List[str] = []
    projects: List[str] = []
    research: List[str] = []
    certifications: List[str] = []
    summary: str = ""

def refresh_jobs_cache_if_needed(force: bool = False):
    current_time = time.time()
    if not force and GLOBAL_CACHE["df"] is not None and (current_time - GLOBAL_CACHE["last_updated"] < CACHE_TTL_SECONDS):
        return

    with CACHE_LOCK:
        if not force and GLOBAL_CACHE["df"] is not None and (current_time - GLOBAL_CACHE["last_updated"] < CACHE_TTL_SECONDS):
            return

        try:
            if not sheet_url:
                raise ValueError("Cannot pull data because sheet_url configuration is broken or missing.")

            print(f"Pulling active vacancies from Google Sheets pipeline...")
            df = pd.read_csv(sheet_url)

            # Clean trailing spaces from column names
            df.columns = [c.strip() for c in df.columns]

            if len(df) == 0:
                print(" Google Sheet data source is currently empty.")
                return

            # --- HARDCODED TO YOUR EXACT 16-COLUMN SCHEMA ---
            title_col = "title"
            desc_col = "description"
            company_col = "companyName"
            location_col = "location"
            
            # Prioritize jobUrl, fallback to applyUrl if jobUrl isn't populated
            link_col = "jobUrl" if "jobUrl" in df.columns else "applyUrl"

            # Double check to ensure these core columns actually exist in the fetched sheet
            for col in [title_col, desc_col, company_col, location_col]:
                if col not in df.columns:
                    raise KeyError(f" Missing expected column '{col}' in your Google Sheet! Please verify spelling.")

            # Fill empty cell values safely to avoid breaking string parsing
            df[title_col] = df[title_col].fillna("Job Opportunity").astype(str)
            df[desc_col] = df[desc_col].fillna("").astype(str)
            df[company_col] = df[company_col].fillna("Tech Company").astype(str)
            df[location_col] = df[location_col].fillna("Remote/Unspecified").astype(str)

            training_features = []
            for idx in range(len(df)):
                # Combining title, description, workType, and experienceLevel for a strong BERT match
                work_type = str(df["workType"].iloc[idx]) if "workType" in df.columns and pd.notna(df["workType"].iloc[idx]) else ""
                exp_level = str(df["experienceLevel"].iloc[idx]) if "experienceLevel" in df.columns and pd.notna(df["experienceLevel"].iloc[idx]) else ""
                
                combined_job_text = (
                    f"Title: {df[title_col].iloc[idx]} | "
                    f"Type: {work_type} | "
                    f"Experience Level: {exp_level} | "
                    f"Description: {df[desc_col].iloc[idx]}"
                )
                training_features.append(combined_job_text)

            print("Compiling matrix map using BERT embeddings...")
            X_train = model.encode(training_features, show_progress_bar=False)

            GLOBAL_CACHE.update({
                "df": df, "X_train": X_train, "title_col": title_col, "desc_col": desc_col,
                "company_col": company_col, "location_col": location_col, "link_col": link_col,
                "exp_col": None, "last_updated": current_time
            })
            print("Memory Cache successfully updated using your exact 16-column layout keys.")
        except Exception as e:
            print("Sheet Synchronization Failure:", str(e))
            GLOBAL_CACHE.update({
                "df": pd.DataFrame(),
                "X_train": np.empty((0, 0)),
                "last_updated": current_time,
                "title_col": "",
                "desc_col": "",
                "company_col": None,
                "location_col": None,
                "link_col": None,
                "exp_col": None,
            })
            return

def get_job_recommendations(user_data: Dict[str, Any], top_k: int = 5) -> List[dict]:
    try:
        refresh_jobs_cache_if_needed()
        df = GLOBAL_CACHE["df"]
        X_train = GLOBAL_CACHE["X_train"]

        if df is None or len(df) == 0:
            print("Matcher warning: Job DataFrame is empty or not loaded.")
            return []

        summary_text = str(user_data.get("summary", "")).strip()
        skills_input = user_data.get("skills", [])
        if isinstance(skills_input, list):
            skills = [
                str(skill.get("name", "") if isinstance(skill, dict) else skill).strip()
                for skill in skills_input
            ]
        else:
            skills = [skill.strip() for skill in str(skills_input).split(",") if skill.strip()]
        skills = [skill for skill in skills if skill and skill.lower() not in {"extracted profile", "see cv details"}]
        skills_text = ", ".join(skills)

        edu_list = user_data.get("education", [])
        edu_text = " ".join([str(e) for e in edu_list]).strip() if isinstance(edu_list, list) else str(edu_list).strip()
        exp_list = user_data.get("experience", [])
        exp_text = " ".join([str(e) for e in exp_list]).strip() if isinstance(exp_list, list) else str(exp_list).strip()
        project_list = user_data.get("projects", [])
        project_text = " ".join([str(project) for project in project_list]).strip() if isinstance(project_list, list) else str(project_list).strip()
        research_list = user_data.get("research", [])
        research_text = " ".join([str(item) for item in research_list]).strip() if isinstance(research_list, list) else str(research_list).strip()
        cert_list = user_data.get("certifications", user_data.get("certificates", []))
        cert_text = " ".join([str(c) for c in cert_list]).strip() if isinstance(cert_list, list) else str(cert_list).strip()

        if not any((skills_text, summary_text, exp_text, project_text, research_text, edu_text, cert_text)):
            return []

        user_profile_text = (
            f"Skills: {skills_text} | Summary: {summary_text} | Experience: {exp_text} | "
            f"Projects: {project_text} | Research: {research_text} | "
            f"Education: {edu_text} | Certifications: {cert_text}"
        )

        print(f"Encoding CV Vector string snippet: {user_profile_text[:120]}...")
        user_vector = model.encode([user_profile_text])

        if top_k <= 0 or len(df) == 0:
            return []

        semantic_scores = cosine_similarity(user_vector, X_train)[0]

        matched_list = []
        title_col = GLOBAL_CACHE["title_col"]
        desc_col = GLOBAL_CACHE["desc_col"]
        company_col = GLOBAL_CACHE["company_col"]
        location_col = GLOBAL_CACHE["location_col"]
        link_col = GLOBAL_CACHE["link_col"]

        for idx, semantic_score in enumerate(semantic_scores):
            row = df.iloc[idx]
            work_type = str(row.get("workType", "")) if pd.notna(row.get("workType", "")) else ""
            exp_level = str(row.get("experienceLevel", "")) if pd.notna(row.get("experienceLevel", "")) else ""
            job_text = " ".join([
                str(row[title_col]),
                str(row[desc_col]),
                work_type,
                exp_level,
            ])
            match_percentage, matched_skills = _score_job_match(
                float(semantic_score),
                skills,
                job_text,
            )

            matched_list.append({
                "job_title": str(row[title_col]),
                "company": str(row[company_col]) if company_col and pd.notna(row[company_col]) else "Tech Company",
                "location": str(row[location_col]) if location_col and pd.notna(row[location_col]) else "Remote",
                "match_percentage": match_percentage,
                "matched_skills": matched_skills,
                "job_description": str(row[desc_col]),
                "job_link": str(row[link_col]) if link_col and pd.notna(row[link_col]) else "https://www.linkedin.com"
            })

        ranked_jobs = sorted(
            matched_list,
            key=lambda job: job["match_percentage"],
            reverse=True,
        )
        return [
            job for job in ranked_jobs
            if job["match_percentage"] >= MIN_RECOMMENDATION_SCORE
        ][:top_k]
    except Exception as e:
        print("Matching Engine Execution Error:", str(e))
        raise e


def _normalize_match_text(text: str) -> str:
    normalized = str(text or "").lower()
    substitutions = (
        (r"(?<![a-z0-9])c\+\+(?![a-z0-9])", "cplusplus"),
        (r"\bc\s+plus\s+plus\b", "cplusplus"),
        (r"(?<![a-z0-9])c#(?![a-z0-9])", "csharp"),
        (r"\bc\s+sharp\b", "csharp"),
        (r"(?<![a-z0-9])\.net(?![a-z0-9])", "dotnet"),
        (r"\bnode\s*\.?\s*js\b", "nodejs"),
        (r"\breact\s*\.?\s*js\b", "react"),
        (r"\bjavascript\b|\bjs\b", "javascript"),
        (r"\btypescript\b|\bts\b", "typescript"),
        (r"\bml\b", "machine learning"),
        (r"\bsklearn\b", "scikit learn"),
        (r"\bpostgres\b", "postgresql"),
    )
    for pattern, replacement in substitutions:
        normalized = re.sub(pattern, replacement, normalized)
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def _score_job_match(
    semantic_similarity: float,
    resume_skills: List[str],
    job_text: str,
) -> tuple[int, List[str]]:
    calibrated_semantic = max(
        0.0,
        min(100.0, (semantic_similarity - 0.25) / 0.50 * 100),
    )

    normalized_job = f" {_normalize_match_text(job_text)} "
    matched_skills = []
    for skill in resume_skills:
        normalized_skill = _normalize_match_text(skill)
        if normalized_skill and f" {normalized_skill} " in normalized_job and skill not in matched_skills:
            matched_skills.append(skill)

    if not resume_skills:
        return round(calibrated_semantic * 0.35), matched_skills

    if not matched_skills:
        return round(min(30.0, calibrated_semantic * 0.35)), matched_skills

    skill_coverage = min(100.0, len(matched_skills) / min(len(resume_skills), 4) * 100)
    combined_score = (calibrated_semantic * skill_coverage) ** 0.5
    return round(combined_score), matched_skills

@router.post("/match_jobs_engine")
def match_jobs_engine(payload: Dict[str, Any] = None):
    user_profile = payload or {}
    recommendations = get_job_recommendations(user_profile, top_k=5)
    print(f"Sending back {len(recommendations)} matches directly to the web client engine map.")
    
    return {"job_matching_engine_results": recommendations}