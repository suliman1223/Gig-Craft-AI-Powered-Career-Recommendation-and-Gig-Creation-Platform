"""Generate a freelance gig from structured resume parser output."""

import json
import os
import re
from typing import Any, Dict, List
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


def _load_runtime_env() -> None:
    if not load_dotenv:
        return
    workspace_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    search_paths = [
        os.getcwd(),
        workspace_root,
        os.path.join(workspace_root, "backend", "server"),
        os.path.dirname(__file__),
    ]
    seen = set()
    for base_path in search_paths:
        env_path = os.path.join(base_path, ".env")
        if env_path not in seen and os.path.isfile(env_path):
            seen.add(env_path)
            load_dotenv(env_path, override=False)


_load_runtime_env()

BASE_PRICE = 3
PRICE_PER_SKILL = 3
PRICE_PER_PROJECT = 4
EXPERIENCE_BONUS = {"beginner": 0, "intermediate": 35, "advanced": 75}
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"


def _resolve_gemini_model() -> str:
    model_name = (os.getenv("GEMINI_MODEL") or GEMINI_MODEL or "gemini-2.5-flash").strip()
    if model_name.startswith("models/"):
        model_name = model_name.removeprefix("models/")
    if model_name.lower() == "gemini-3.1-pro":
        return "gemini-3.1-pro-preview"
    return model_name


def _as_text(value: Any) -> str:
    if isinstance(value, list):
        return " ".join(str(item).strip() for item in value if str(item).strip())
    if isinstance(value, dict):
        return " ".join(str(item).strip() for item in value.values() if str(item).strip())
    return str(value or "").strip()


def _as_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value or "").strip()
    return [text] if text else []


def _clean_skill(skill: str) -> str:
    return re.sub(r"\s+", " ", skill).strip(" .,-")


def _normalize_skill_name(skill: str) -> str:
    return re.sub(r"[\s/_-]+", " ", str(skill or "").lower()).strip()


def _sanitize_generated_tags(tags: Any, valid_skills: List[str]) -> List[str]:
    cleaned_tags = []
    seen = set()
    valid_lookup = {_normalize_skill_name(skill): skill for skill in valid_skills}
    for tag in _as_list(tags):
        normalized = _normalize_skill_name(tag)
        if not normalized:
            continue
        matched_skill = valid_lookup.get(normalized)
        if matched_skill and matched_skill not in seen:
            cleaned_tags.append(matched_skill)
            seen.add(matched_skill)
    return cleaned_tags or list(valid_skills)


def _selected_resume_skills(resume: Dict[str, Any]) -> List[str]:
    extracted_skills = list(dict.fromkeys(
        _clean_skill(skill) for skill in _as_list(resume.get("skills", [])) if _clean_skill(skill)
    ))
    requested_skills = resume.get("selected_skills")
    if requested_skills is None:
        return extracted_skills
    extracted_by_name = {skill.lower(): skill for skill in extracted_skills}
    selected_skills = []
    for skill in _as_list(requested_skills):
        matched_skill = extracted_by_name.get(_clean_skill(skill).lower())
        if matched_skill and matched_skill not in selected_skills:
            selected_skills.append(matched_skill)
    return selected_skills


def _infer_experience_level(resume: Dict[str, Any]) -> str:
    experience_text = _as_text(resume.get("experience", [])).lower()
    summary_text = _as_text(resume.get("summary", [])).lower()
    combined_text = f"{experience_text} {summary_text}"
    if any(term in combined_text for term in ("senior", "lead", "principal", "architect")):
        return "advanced"
    if any(term in combined_text for term in ("intern", "student", "junior", "entry level")):
        return "beginner"
    if experience_text and experience_text not in {"see work history", "see cv details"}:
        return "intermediate"
    return "beginner"


def _display_role(skills: List[str], resume: Dict[str, Any]) -> str:
    skill_text = " ".join(skills).lower()
    combined_text = f"{skill_text} {_as_text(resume.get('summary', []))} {_as_text(resume.get('experience', []))}".lower()

    uiux_keywords = (
        "ui/ux", "ux design", "ui design", "user interface", "user experience", "ux research",
        "wireframing", "prototyping", "figma", "adobe xd", "design system", "interaction design",
        "mobile design", "product design"
    )
    if any(keyword in combined_text for keyword in uiux_keywords):
        return "UI/UX design"

    mobile_keywords = ("mobile", "flutter", "react native", "android", "ios", "kotlin", "swift")
    if any(keyword in combined_text for keyword in mobile_keywords):
        return "mobile app development"

    python_keywords = ("python", "fastapi", "flask", "django", "pandas", "numpy")
    if any(keyword in skill_text for keyword in python_keywords):
        return "Python development"

    web_keywords = ("react", "javascript", "html", "css", "node.js", "node", "typescript", "next.js", "vue")
    if any(keyword in skill_text for keyword in web_keywords):
        return "modern web development"

    ai_keywords = ("deep learning", "machine learning", "transformers", "langchain", "llm", "nlp", "computer vision")
    if any(keyword in skill_text for keyword in ai_keywords):
        return "AI-powered digital solutions"

    return "custom digital solutions"


def calculate_gig_price(skill_count: int, project_count: int, experience_level: str) -> Dict[str, Any]:
    normalized_level = experience_level if experience_level in EXPERIENCE_BONUS else "beginner"
    formula_total = BASE_PRICE + skill_count * PRICE_PER_SKILL + project_count * PRICE_PER_PROJECT + EXPERIENCE_BONUS[normalized_level]
    return {
        "currency": "USD",
        "minimum": max(25, round(formula_total * 0.85)),
        "maximum": round(formula_total * 1.15),
        "recommended": formula_total,
        "formula": "base + (skills x skill rate) + (projects x project rate) + experience bonus",
        "formula_inputs": {
            "base": BASE_PRICE, "skill_count": skill_count, "skill_rate": PRICE_PER_SKILL,
            "project_count": project_count, "project_rate": PRICE_PER_PROJECT,
            "experience_level": normalized_level, "experience_bonus": EXPERIENCE_BONUS[normalized_level],
        },
        "model": "rule_based_baseline",
    }


def _extract_model_json_text(response_text: str) -> Dict[str, Any]:
    cleaned = response_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _generate_gig_with_gemini(resume: Dict[str, Any], skills: List[str], experience_level: str) -> Dict[str, Any]:
    gemini_api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or GEMINI_API_KEY
    model_name = _resolve_gemini_model()
    if not gemini_api_key:
        raise RuntimeError(
            "Gemini is not configured. Add GEMINI_API_KEY to ai_work/.env and restart the AI service."
        )
    endpoint = f"{GEMINI_ENDPOINT}/{model_name}:generateContent?key={gemini_api_key}"
    prompt = f"""Create one freelance service gig from this extracted resume.
Selected skills: {json.dumps(skills)}
Selected experience level: {experience_level}
Resume data: {json.dumps(resume, default=str)}

Return valid JSON with exactly these fields: title, description, category, tags.
Tags must be an array of selected skills only.
Keep the description professional, specific, and under 80 words.
"""
    request_body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "topP": 0.9,
            "responseMimeType": "application/json",
        },
    }).encode("utf-8")
    try:
        request = Request(
            endpoint,
            data=request_body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=45) as response:
            payload = json.loads(response.read().decode("utf-8"))
        response_text = payload["candidates"][0]["content"]["parts"][0]["text"]
        generated = _extract_model_json_text(response_text)
        required_fields = ("title", "description", "category")
        if not all(isinstance(generated.get(field), str) and generated[field].strip() for field in required_fields):
            raise RuntimeError("Gemini returned incomplete gig data. Please try generating the gig again.")
        tags = generated.get("tags", skills)
        if not isinstance(tags, list):
            tags = skills
        cleaned_tags = _sanitize_generated_tags(tags, skills)
        description = generated["description"].strip()
        return {
            "title": generated["title"].strip(), "description": description,
            "category": generated["category"].strip(), "tags": cleaned_tags,
        }
    except HTTPError as error:
        try:
            error_payload = json.loads(error.read().decode("utf-8"))
            provider_message = error_payload.get("error", {}).get("message", "")
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
            provider_message = ""
        message = f"Gemini gig generation failed (HTTP {error.code})."
        if provider_message:
            message = f"{message} {provider_message}"
        raise RuntimeError(message) from error
    except (URLError, TimeoutError, OSError) as error:
        raise RuntimeError(
            f"Could not connect to Gemini for gig generation ({type(error).__name__}). Check the AI service network and retry."
        ) from error
    except (json.JSONDecodeError, KeyError, IndexError, TypeError, ValueError) as error:
        raise RuntimeError(
            f"Gemini returned an invalid gig response ({type(error).__name__}). Please try again."
        ) from error


def _fallback_gig_from_resume(resume: Dict[str, Any], skills: List[str], experience_level: str) -> Dict[str, Any]:
    projects = _as_list(resume.get("projects", []))
    summary = _as_text(resume.get("summary", []))
    role = _display_role(skills, resume)
    title = f"{role} services for {resume.get('name', 'your business')}"
    if len(skills) > 0:
        primary_skill = skills[0]
        title = f"{primary_skill} {role} solutions"
    description = (
        f"I build {role.lower()} solutions using {', '.join(skills[:4]) or 'your selected skills'} "
        f"to help clients launch, improve, and automate digital work. "
        f"I turn resume strengths into practical, client-ready results and deliver clear, reliable output."
    )
    if summary:
        description = (
            f"I bring a practical {role.lower()} approach to projects using {', '.join(skills[:4]) or 'key skills'} "
            f"from your experience. I can help with product delivery, implementation, and polished digital work "
            f"that is ready for real client use."
        )
    category = "Web & App Development" if any(skill.lower() in {"react", "node", "javascript", "html", "css"} for skill in skills) else "AI & Automation"
    if any(skill.lower() in {"figma", "ui", "ux", "design"} for skill in skills):
        category = "Design & Branding"

    return {
        "title": title,
        "description": description,
        "category": category,
        "tags": skills[:6],
        "experience_level": experience_level,
    }


def generate_gig_from_resume(resume: Dict[str, Any]) -> Dict[str, Any]:
    skills = _selected_resume_skills(resume)
    if not skills:
        raise ValueError("Select at least one skill from the extracted resume.")

    projects = _as_list(resume.get("projects", []))
    experience_level = resume.get("experience_level") or _infer_experience_level(resume)
    price = calculate_gig_price(len(skills), len(projects), experience_level)

    gemini_api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or GEMINI_API_KEY
    if not gemini_api_key:
        raise RuntimeError(
            "Gemini is not configured. Add GEMINI_API_KEY to ai_work/.env and restart the AI service."
        )
    generated_gig = _generate_gig_with_gemini(resume, skills, experience_level)

    sanitized_tags = _sanitize_generated_tags(generated_gig.get("tags", skills), skills)

    return {
        "title": generated_gig["title"],
        "description": generated_gig["description"],
        "category": generated_gig["category"],
        "tags": sanitized_tags,
        "experience_level": experience_level,
        "price": price,
        "source": {
            "skills_used": skills,
            "projects_used": projects,
            "summary_used": _as_text(resume.get("summary", [])),
            "generation_model": f"gemini:{_resolve_gemini_model()}",
        },
    }
