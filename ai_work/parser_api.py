import io
import re
import os
from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware  # 1. Import CORS framework
from typing import List
import pdfplumber
import docx
from gig_generation import generate_gig_from_resume
from career_guidance import generate_career_guidance

# IMPORT the router and the warm-up function from matcher.py
from matcher import router as matching_router, refresh_jobs_cache_if_needed

app = FastAPI(title="Gig-Craft AI Platform API")

#  CONFIGURE CORS MIDDLEWARE 

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],             # Allows requests from React, Vue, Next.js, etc.
    allow_credentials=True,
    allow_methods=["*"],             # Explicitly handles OPTIONS, POST, GET, etc.
    allow_headers=["*"],             # Allows standard/custom authentication headers
)

# Connect the matching endpoints directly to this file *after* CORS rules are active
app.include_router(matching_router)


@app.on_event("startup")
def startup_event():
    """Builds google sheet data cache on execution startup."""
    refresh_jobs_cache_if_needed(force=True)


def extract_text_from_file(file: UploadFile) -> str:
    filename = file.filename.lower()
    text = ""
    file_bytes = file.file.read()
    
    if filename.endswith(".pdf"):
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
                    
    elif filename.endswith(".docx"):
        doc = docx.Document(io.BytesIO(file_bytes))
        text = "\n".join([para.text for para in doc.paragraphs])
        
    file.file.seek(0)
    return text


def parse_resume_text(text: str) -> dict:
    raw_lines = [line.strip() for line in text.split("\n")]
    clean_lines = [l for l in raw_lines if l]
    full_text = "\n".join(clean_lines)
    lower_text = full_text.lower()

    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", full_text)
    github_match = re.search(r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9_.-]+)(?:[/?#][^\s]*)?", full_text, re.IGNORECASE)
    linkedin_match = re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/(?:in/)?([A-Za-z0-9_.-]+)(?:[/?#][^\s]*)?", full_text, re.IGNORECASE)
    location_match = re.search(r"\b(?:Pakistan|Islamabad|Karachi|Lahore|Rawalpindi|Abbottabad|Peshawar|Quetta|Dubai|United Kingdom|United States|Canada|Germany|Australia)\b", full_text, re.IGNORECASE)

    name_guess = ""
    for line in clean_lines[:15]:
        if len(line) < 3 or len(line) > 60:
            continue
        if re.fullmatch(r"[A-Z][A-Za-z'\-. ]+", line) or re.fullmatch(r"[A-Z][A-Za-z'\-. ]+(?:\s+[A-Z][A-Za-z'\-. ]+)+", line):
            if not re.search(r"\b(software|developer|engineer|student|intern|resume|cv|summary|skills|experience|education|projects)\b", line, re.IGNORECASE):
                name_guess = line
                break

    role_title_pattern = re.compile(
        r"\b(?:full[\s-]?stack|front[- ]?end|back[- ]?end|software|web|mobile|"
        r"AI(?:\s*/\s*ML)?|machine learning|data (?:scientist|analyst|engineer)|"
        r"devops|cloud|cybersecurity|UI/UX|UX designer|product manager)\b",
        re.IGNORECASE,
    )
    cv_title = ""
    section_heading_pattern = re.compile(
        r"^(?:summary|professional summary|objective|profile|about me|skills|technical skills|"
        r"experience|work experience|employment history|work history|education|academic background|"
        r"qualifications|projects|certifications)\s*[:\-]?$",
        re.IGNORECASE,
    )
    for line in clean_lines[:20]:
        if section_heading_pattern.fullmatch(line):
            break
        if line == name_guess or "@" in line or re.search(r"https?://|www\.", line, re.IGNORECASE):
            continue
        title_candidate = re.split(r"\s*[|•]\s*", line, maxsplit=1)[0].strip(" -–")
        if len(title_candidate) <= 80 and role_title_pattern.search(title_candidate):
            cv_title = title_candidate
            break

    cgpa_label = r"(?:C\.?\s*G\.?\s*P\.?\s*A\.?|G\.?\s*P\.?\s*A\.?|grade\s+point\s+average)"
    cgpa_score = r"(\d+(?:[.,]\d+)?(?:\s*(?:/|out\s+of)\s*\d+(?:[.,]\d+)?)?)"
    cgpa_patterns = [
        rf"(?<!\w){cgpa_label}(?!\w)(?:\s*\([^\n)]*\))?\s*[:=\-]?\s*{cgpa_score}",
        rf"(?<!\w){cgpa_score}\s*{cgpa_label}(?!\w)",
    ]
    cgpa_value = next(
        (match.group(1) for pattern in cgpa_patterns if (match := re.search(pattern, full_text, re.IGNORECASE))),
        "",
    )
    cgpa = re.sub(r"\s+", "", cgpa_value).replace(",", ".")
    cgpa = re.sub(r"outof", "/", cgpa, flags=re.IGNORECASE)

    headings = {
        "summary": ["summary", "professional summary", "objective", "profile", "about me"],
        "skills": ["skills", "technical skills", "core competencies", "technologies", "expertise"],
        "experience": ["experience", "work experience", "employment history", "work history"],
        "projects": ["projects", "academic projects", "personal projects", "portfolio"],
        "education": ["education", "academic background", "qualifications"]
    }

    indices = {}
    for section, keywords in headings.items():
        for kw in keywords:
            match = re.search(r'(?:^|\n)' + re.escape(kw) + r'(?:\s*[\:\-\|]|\s*\n)', lower_text)
            if match:
                indices[section] = match.start()
                break

    sorted_sections = sorted(indices.items(), key=lambda x: x[1])
    sections_content = {"summary": "", "skills": "", "experience": "", "projects": "", "education": ""}

    for i in range(len(sorted_sections)):
        current_sec, start_idx = sorted_sections[i]
        end_idx = sorted_sections[i+1][1] if i + 1 < len(sorted_sections) else len(full_text)
        chunk = full_text[start_idx:end_idx].strip()
        chunk_lines = chunk.split("\n")
        if chunk_lines:
            sections_content[current_sec] = "\n".join(chunk_lines[1:]).strip()

    skills_block = sections_content["skills"]
    skills_list = []
    if skills_block:
        raw_items = re.split(r'[,\|•\t\n]|\s{2,}', skills_block)
        skills_list = [item.strip() for item in raw_items if item.strip() and len(item.strip()) < 30]

    if not skills_list:
        common_vocab = ["python", "javascript", "html", "css", "react", "node", "express", "mongodb", "sql", "flutter", "dart", "machine learning", "deep learning", "java", "c++", "unity", "c#", "git", "fastapi", "flask"]
        for v in common_vocab:
            if re.search(r'\b' + re.escape(v) + r'\b', lower_text):
                skills_list.append(v.title() if len(v) > 3 else v.upper())

    education_list = [s.strip() for s in sections_content["education"].split("\n") if s.strip()] if sections_content["education"] else []
    experience_list = [s.strip() for s in sections_content["experience"].split("\n") if s.strip()] if sections_content["experience"] else []

    if not cv_title:
        for experience_item in experience_list:
            title_candidate = re.split(r"\s*[|•,–—]\s*|\s+-\s+", experience_item, maxsplit=1)[0].strip()
            if len(title_candidate) <= 80 and role_title_pattern.search(title_candidate):
                cv_title = title_candidate
                break

    project_candidates = [s.strip() for s in sections_content["projects"].split("\n") if s.strip()] if sections_content["projects"] else []
    if not project_candidates:
        for line in clean_lines:
            stripped = line.strip("-•* ")
            if re.search(r'\b(project|portfolio|application|dashboard|website|system|app|platform|mobile app)\b', line, re.IGNORECASE) and len(line) < 180:
                project_candidates.append(stripped)
            elif len(line) > 20 and re.search(r'\b(built|developed|created|designed|implemented|launched|optimized)\b', line, re.IGNORECASE):
                project_candidates.append(stripped)

    if not project_candidates[:3]:
        project_candidates = ["Portfolio project"]

    project_candidates = [p for p in project_candidates if not re.fullmatch(r"(projects|project|portfolio|personal projects|academic projects)", p, re.IGNORECASE)]
    project_candidates = [p for p in project_candidates if p and len(p) < 220][:5]

    return {
        "name": name_guess or "Your Name",
        "cv_title": cv_title,
        "cgpa": cgpa,
        "location": location_match.group(0) if location_match else "Pakistan",
        "email": email_match.group(0) if email_match else "your.email@example.com",
        "github": f"https://github.com/{github_match.group(1)}" if github_match else "https://github.com/your-profile",
        "linkedin": f"https://linkedin.com/in/{linkedin_match.group(1)}" if linkedin_match else "https://linkedin.com/in/your-profile",
        "summary": sections_content["summary"] if sections_content["summary"] else full_text[:300],
        "skills": skills_list if skills_list else ["Extracted Profile"],
        "education": education_list if education_list else ["See CV details"],
        "experience": experience_list if experience_list else ["See work history"],
        "projects": project_candidates[:5],
        "certifications": [],
        "languages": ["English"]
    }


@app.post("/parse_resume")
async def parse_resume(file: UploadFile = File(...)):
    try:
        raw_text = extract_text_from_file(file)
        return parse_resume_text(raw_text)
    except Exception as e:
        return {"error": f"Extraction failed: {str(e)}"}


@app.post("/generate_gig")
async def generate_gig(resume: dict):
    """Generate a rule-based gig from the response returned by /parse_resume."""
    try:
        return generate_gig_from_resume(resume)
    except Exception as e:
        return {"error": f"Gig generation failed: {str(e)}"}


@app.post("/career_guidance")
async def career_guidance(payload: dict):
    """Return guidance for a target role when the fit score is below 50%."""
    try:
        resume = payload.get("resume") or {}
        target_role = payload.get("target_role") or payload.get("career_role") or "target role"
        job_description = payload.get("job_description") or ""
        job_requirements = payload.get("job_requirements") or []
        match_percentage = payload.get("match_percentage")
        return generate_career_guidance(
            resume=resume,
            target_role=target_role,
            job_description=job_description,
            job_requirements=job_requirements,
            match_percentage=match_percentage,
        )
    except Exception as e:
        return {"error": f"Career guidance failed: {str(e)}", "triggered": True}


