import io
import re
import os
from fastapi import FastAPI, UploadFile, File, HTTPException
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


def validate_cv_document(raw_text: str) -> dict:
    text = re.sub(r"\s+", " ", (raw_text or "").strip())
    lower_text = text.lower()
    lines = [line.strip() for line in (raw_text or "").splitlines() if line.strip()]

    if len(text) < 100:
        return {
            "status": "error",
            "is_cv": False,
            "message": "This document appears empty or contains only images. Please upload a text-based PDF or DOCX CV.",
        }

    real_email = re.search(r"(?!.*your[\.-]?email)[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    has_phone = bool(re.search(r"(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)\d{6,12}", text))
    has_linkedin = bool(re.search(r"linkedin\.com/(?:in/)?[A-Za-z0-9_.-]+", text, re.IGNORECASE))
    has_cv_heading = any(
        re.fullmatch(r"(?:curriculum vitae|resume|cv)(?:\s+of\s+[A-Za-z][A-Za-z .'-]{1,60})?", line, re.IGNORECASE)
        for line in lines[:5]
    )
    detected_sections = {
        section
        for line in lines
        for section, _ in [_section_heading(line)]
        if section
    }
    core_section_count = len(detected_sections & {"skills", "experience", "education"})
    has_identity = bool(real_email or has_phone or has_linkedin)

    is_project_proposal = bool(re.search(
        r"\b(project proposal|scope document|project report|research proposal)\b",
        lower_text,
        re.IGNORECASE,
    ))
    if is_project_proposal and not has_cv_heading and not has_identity:
        return {
            "status": "error",
            "is_cv": False,
            "message": "This appears to be a project or proposal document, not a CV or resume.",
        }

    if core_section_count < 2 or not (has_identity or has_cv_heading):
        return {
            "status": "error",
            "is_cv": False,
            "message": "This document is missing the CV structure or contact details needed for profile extraction. Please upload a complete CV or resume.",
        }

    return {"status": "success", "is_cv": True, "message": "Valid CV detected"}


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
        paragraphs = [para.text for para in doc.paragraphs if para.text.strip()]
        table_rows = [
            " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            for table in doc.tables
            for row in table.rows
        ]
        text = "\n".join(paragraphs + [row for row in table_rows if row])
        
    file.file.seek(0)
    return text


SECTION_ALIASES = {
    "summary": ("professional summary", "career summary", "summary", "objective", "profile", "about me"),
    "skills": ("technical skills", "core competencies", "key skills", "skills", "technologies", "expertise"),
    "experience": ("professional experience", "work experience", "employment history", "work history", "experience", "employment", "work experience and achievements"),
    "education": ("academic background", "educational background", "education", "qualifications", "academic qualifications"),
    "projects": ("academic projects", "personal projects", "key projects", "selected projects", "projects", "portfolio"),
    "research": ("research experience", "research projects", "research and publications", "publications and research", "research", "publications", "research interests"),
    "certifications": ("professional certifications", "certifications and licenses", "certifications and courses", "certificates and courses", "certifications", "certificates", "licenses", "courses"),
    "languages": ("language proficiency", "languages", "language skills"),
}


def _normalize_section_heading(value: str) -> str:
    normalized = re.sub(r"^\s*(?:\d+[.)]\s*)?[\W_]+|[\W_]+\s*$", "", value.lower())
    return re.sub(r"\s+", " ", normalized.replace("&", " and ")).strip()


def _section_heading(line: str):
    cleaned = re.sub(r"^\s*(?:[-•*]\s*|\d+[.)]\s*)", "", line).strip()
    normalized = _normalize_section_heading(cleaned)
    for section, aliases in SECTION_ALIASES.items():
        if normalized in aliases:
            return section, ""

    for delimiter in (":", "|", " - ", " – ", " — "):
        if delimiter in cleaned:
            heading, content = cleaned.split(delimiter, 1)
            normalized_heading = _normalize_section_heading(heading)
            for section, aliases in SECTION_ALIASES.items():
                if normalized_heading in aliases:
                    return section, content.strip()
    return None, ""


def parse_resume_text(text: str) -> dict:
    raw_lines = [line.strip() for line in text.split("\n")]
    clean_lines = [l for l in raw_lines if l]
    full_text = "\n".join(clean_lines)
    lower_text = full_text.lower()

    email_candidates = re.finditer(
        r"(?<![\w.-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w.-])",
        full_text,
    )
    email = next(
        (
            match.group(0).strip(".,;)")
            for match in email_candidates
            if not re.search(
                r"(?:example\.(?:com|net)|placeholder|your[\.\-_]?email)",
                match.group(0),
                re.I,
            )
        ),
        "",
    )

    phone_match = re.search(
        r"(?:\+?\d{1,3}[\s.-]*)?(?:\(?\d{2,4}\)?[\s.-]*)\d{3}[\s.-]*\d{4,7}",
        full_text,
    )
    github_match = re.search(r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9_.-]+)(?:[/?#][^\s]*)?", full_text, re.IGNORECASE)
    linkedin_match = re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/(?:in/)?([A-Za-z0-9_.-]+)(?:[/?#][^\s]*)?", full_text, re.IGNORECASE)
    location_match = re.search(
        r"\b(?:Pakistan|Islamabad|Karachi|Lahore|Rawalpindi|Abbottabad|Peshawar|Quetta|Dubai|United Kingdom|United States|Canada|Germany|Australia|United Arab Emirates|UAE|India|London|Toronto|Sydney)\b",
        full_text,
        re.IGNORECASE,
    )

    name_guess = ""
    name_label_match = re.search(
        r"(?im)^\s*(?:full\s*name|name)\s*[:\-]\s*([A-Za-z][A-Za-z .'-]{2,79})\s*$",
        full_text,
    )
    if name_label_match:
        name_guess = name_label_match.group(1).strip()

    if not name_guess:
        for line in clean_lines[:15]:
            if len(line) < 3 or len(line) > 60:
                continue
            if re.search(r"\b(university|college|school|campus|institute|academy|resume|curriculum|software|developer|engineer|student|intern|summary|skills|experience|education|projects|address|phone|email)\b", line, re.IGNORECASE):
                continue
            words = re.findall(r"[A-Za-z][A-Za-z'-]*", line)
            if 2 <= len(words) <= 5 and re.fullmatch(r"[A-Za-z][A-Za-z '\-.]*", line):
                title_like = all(word[:1].isupper() for word in words)
                uppercase = line.isupper()
                if title_like or uppercase:
                    name_guess = line.title() if title_like else line
                    break

    role_title_pattern = re.compile(
        r"\b(?:full[\s-]?stack|front[- ]?end|back[- ]?end|software|web|mobile|"
        r"AI(?:\s*/\s*ML)?|machine learning|data (?:scientist|analyst|engineer)|"
        r"devops|cloud|cybersecurity|UI/UX|UX designer|product manager)\b",
        re.IGNORECASE,
    )
    cv_title = ""
    for line in clean_lines[:20]:
        if _section_heading(line)[0]:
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

    section_lines = {section: [] for section in SECTION_ALIASES}
    active_section = None
    for line in clean_lines:
        section, inline_content = _section_heading(line)
        if section:
            active_section = section
            if inline_content:
                section_lines[active_section].append(inline_content)
            continue
        if active_section:
            section_lines[active_section].append(line.strip(" \t-•*"))

    sections_content = {
        section: "\n".join(lines).strip()
        for section, lines in section_lines.items()
    }

    skills_list = []
    for line in section_lines["skills"]:
        skills_list.extend(
            item.strip(" \t-•*")
            for item in re.split(r"[,;|•\t]", line)
            if item.strip(" \t-•*") and len(item.strip(" \t-•*")) < 50
        )
    skills_list = list(dict.fromkeys(skills_list))

    education_list = [line for line in section_lines["education"] if line]
    experience_list = [line for line in section_lines["experience"] if line]
    research_list = [line for line in section_lines["research"] if line]

    if not cv_title:
        for experience_item in experience_list:
            title_candidate = re.split(r"\s*[|•,–—]\s*|\s+-\s+", experience_item, maxsplit=1)[0].strip()
            if len(title_candidate) <= 80 and role_title_pattern.search(title_candidate):
                cv_title = title_candidate
                break

    project_candidates = [line for line in section_lines["projects"] if line and len(line) < 220]
    project_candidates = [p for p in project_candidates if not re.fullmatch(r"(projects|project|portfolio|personal projects|academic projects)", p, re.IGNORECASE)]
    project_candidates = project_candidates[:10]

    certification_list = [
        item.strip(" -•*")
        for item in re.split(r"[,;|\n•]", sections_content["certifications"])
        if item.strip(" -•*") and len(item.strip(" -•*")) < 160
    ] if sections_content["certifications"] else []

    language_list = [
        item.strip(" -•*,")
        for item in re.split(r"[,;|\n•]", sections_content["languages"])
        if item.strip(" -•*,") and len(item.strip(" -•*,")) < 60
    ] if sections_content["languages"] else []
    if not language_list:
        language_list = ["English"]

    return {
        "name": name_guess or "Your Name",
        "cv_title": cv_title,
        "cgpa": cgpa,
        "location": location_match.group(0) if location_match else "Pakistan",
        "email": email,
        "phone": phone_match.group(0).strip() if phone_match else "",
        "github": f"https://github.com/{github_match.group(1)}" if github_match else "",
        "linkedin": f"https://linkedin.com/in/{linkedin_match.group(1)}" if linkedin_match else "",
        "summary": sections_content["summary"],
        "skills": skills_list,
        "education": education_list,
        "experience": experience_list,
        "projects": project_candidates,
        "research": research_list,
        "certifications": certification_list,
        "languages": language_list
    }


@app.post("/parse_resume")
async def parse_resume(file: UploadFile = File(...)):
    try:
        raw_text = extract_text_from_file(file)
        validation = validate_cv_document(raw_text)
        if not validation["is_cv"]:
            return validation

        parsed = parse_resume_text(raw_text)
        parsed["status"] = "success"
        parsed["is_cv"] = True
        return parsed
    except Exception as e:
        return {"error": f"Extraction failed: {str(e)}"}


@app.post("/generate_gig")
async def generate_gig(resume: dict):
    """Generate a Gemini-powered gig from the response returned by /parse_resume."""
    try:
        return generate_gig_from_resume(resume)
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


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
