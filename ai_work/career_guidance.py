
"""Career guidance generation using resume context and target role requirements."""

import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    import chromadb
except ImportError:  # pragma: no cover
    chromadb = None

try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # pragma: no cover
    SentenceTransformer = None

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


# ============================================================
# ENVIRONMENT
# ============================================================

def _load_runtime_env() -> None:
    if not load_dotenv:
        return

    workspace_root = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..")
    )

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


# ============================================================
# GEMINI CONFIGURATION
# ============================================================

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"

CHROMA_DB_PATH = os.path.join(
    os.path.dirname(__file__),
    ".chromadb",
    "career_guidance"
)

_EMBEDDING_MODEL = None


def _resolve_gemini_model() -> str:
    model_name = (os.getenv("GEMINI_MODEL") or GEMINI_MODEL or "gemini-2.5-flash").strip()
    if model_name.startswith("models/"):
        model_name = model_name.removeprefix("models/")
    if model_name.lower() == "gemini-3.1-pro":
        return "gemini-3.1-pro-preview"
    return model_name


# ============================================================
# GENERAL HELPERS
# ============================================================

def _as_text(value: Any) -> str:
    if isinstance(value, list):
        return " ".join(
            str(item).strip()
            for item in value
            if str(item).strip()
        )

    if isinstance(value, dict):
        return " ".join(
            str(item).strip()
            for item in value.values()
            if str(item).strip()
        )

    return str(value or "").strip()


def _as_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [
            str(item).strip()
            for item in value
            if str(item).strip()
        ]

    text = str(value or "").strip()

    return [text] if text else []


def _clean_skill(skill: str) -> str:
    return re.sub(
        r"\s+",
        " ",
        str(skill or "")
    ).strip(" .,-")


def _normalize_skill_name(skill: str) -> str:
    return re.sub(
        r"[\s/\\_-]+",
        " ",
        str(skill or "").lower()
    ).strip()


def _extract_model_json_text(
    response_text: str
) -> Dict[str, Any]:

    cleaned = response_text.strip()

    # Remove Markdown code fences if model returns them
    if cleaned.startswith("```"):
        cleaned = re.sub(
            r"^```(?:json)?\s*",
            "",
            cleaned,
            flags=re.IGNORECASE
        )

        cleaned = re.sub(
            r"\s*```$",
            "",
            cleaned
        )

    return json.loads(cleaned)


def _default_missing_skills(
    resume_skills: List[str],
    requirements: List[str]
) -> List[str]:

    normalized_resume = {
        _normalize_skill_name(skill): skill
        for skill in resume_skills
    }

    missing = []

    for requirement in requirements:

        requirement_name = _clean_skill(requirement)

        if not requirement_name:
            continue

        if (
            _normalize_skill_name(requirement_name)
            not in normalized_resume
        ):
            missing.append(requirement_name)

    return missing[:6]


# ============================================================
# RESUME PROCESSING
# ============================================================

def _resume_to_text(
    resume: Dict[str, Any]
) -> str:

    summary = _as_text(
        resume.get("summary", [])
    )

    skills = ", ".join(
        _as_list(
            resume.get("skills", [])
        )
    )

    experience = "\n".join(
        _as_list(
            resume.get("experience", [])
        )
    )

    projects = "\n".join(
        _as_list(
            resume.get("projects", [])
        )
    )

    education = "\n".join(
        _as_list(
            resume.get("education", [])
        )
    )

    lines = [
        f"Summary: {summary}",
        f"Skills: {skills}",
        f"Experience: {experience}",
        f"Projects: {projects}",
        f"Education: {education}",
    ]

    return "\n".join(
        line
        for line in lines
        if line and not line.endswith(": ")
    )


# ============================================================
# CHUNKING
# ============================================================

def _chunk_text(
    text: str,
    chunk_size: int = 400,
    overlap: int = 50
) -> List[str]:

    cleaned = re.sub(
        r"\s+",
        " ",
        text or ""
    ).strip()

    if not cleaned:
        return []

    words = cleaned.split()

    if len(words) <= chunk_size:
        return [cleaned]

    chunks = []

    start = 0

    while start < len(words):

        end = min(
            start + chunk_size,
            len(words)
        )

        chunks.append(
            " ".join(
                words[start:end]
            )
        )

        if end == len(words):
            break

        start = max(
            start + 1,
            end - overlap
        )

    return chunks


# ============================================================
# EMBEDDINGS
# ============================================================

def _fallback_embedding(
    text: str,
    dimension: int = 32
) -> List[float]:

    digest = hashlib.sha256(
        text.lower().encode("utf-8")
    ).digest()

    values = []

    for i in range(dimension):

        base = digest[
            i % len(digest)
        ]

        offset = digest[
            (i * 7) % len(digest)
        ]

        values.append(
            ((base + offset) / 510.0) - 0.5
        )

    return values


def _get_embedding_model():

    global _EMBEDDING_MODEL

    if SentenceTransformer is None:
        return None

    if _EMBEDDING_MODEL is None:

        _EMBEDDING_MODEL = SentenceTransformer(
            "all-MiniLM-L6-v2"
        )

    return _EMBEDDING_MODEL


def _get_embeddings(
    texts: List[str]
) -> List[List[float]]:

    if not texts:
        return []

    model = _get_embedding_model()

    if model is not None:

        try:

            embeddings = model.encode(
                texts,
                convert_to_numpy=True,
                normalize_embeddings=True
            )

            return embeddings.tolist()

        except Exception:
            pass

    return [
        _fallback_embedding(text)
        for text in texts
    ]


# ============================================================
# CHROMADB
# ============================================================

def _get_chroma_collection():

    if chromadb is None:
        return None

    try:

        client = chromadb.PersistentClient(
            path=CHROMA_DB_PATH
        )

        return client.get_or_create_collection(
            name="career_guidance_rag"
        )

    except Exception:
        return None


def _store_resume_context(
    resume: Dict[str, Any],
    target_role: str,
    job_description: str,
    job_requirements: List[str]
) -> List[str]:

    collection = _get_chroma_collection()

    if collection is None:
        return []

    context_text = "\n".join([
        f"Target role: {target_role}",
        f"Job description: {job_description}",
        f"Job requirements: {', '.join(job_requirements)}",
        _resume_to_text(resume),
    ])

    chunks = _chunk_text(
        context_text,
        chunk_size=400,
        overlap=50
    )

    if not chunks:
        return []

    documents = []
    metadatas = []
    ids = []

    for index, chunk in enumerate(chunks):

        documents.append(chunk)

        chunk_hash = hashlib.sha256(chunk.encode("utf-8")).hexdigest()[:12]
        ids.append(f"career-guidance-{index}-{chunk_hash}")

        metadatas.append({
            "target_role": target_role,
            "source": "resume_context",
            "chunk_index": str(index),
        })

    try:

        collection.add(
            documents=documents,
            ids=ids,
            metadatas=metadatas,
            embeddings=_get_embeddings(documents)
        )

    except Exception:

        # Ignore duplicate-ID errors or embedding issues
        try:
            collection.add(
                documents=documents,
                ids=ids,
                metadatas=metadatas
            )
        except Exception:
            pass

    return chunks


def _retrieve_relevant_context(
    resume: Dict[str, Any],
    target_role: str,
    job_description: str,
    job_requirements: List[str],
    top_k: int = 3
) -> List[str]:

    context_text = "\n".join([
        f"Target role: {target_role}",
        f"Job description: {job_description}",
        f"Job requirements: {', '.join(job_requirements)}",
        _resume_to_text(resume),
    ])

    _store_resume_context(
        resume,
        target_role,
        job_description,
        job_requirements
    )

    collection = _get_chroma_collection()

    if collection is not None:

        try:

            query_embedding = _get_embeddings(
                [context_text]
            )[0]

            results = collection.query(
                query_embeddings=[query_embedding],
                n_results=max(
                    1,
                    min(top_k, 3)
                )
            )

            documents = results.get(
                "documents",
                []
            )

            matched = [
                doc
                for group in documents
                for doc in group
                if str(doc).strip()
            ]

            if matched:
                return matched[:top_k]

        except Exception:
            pass

    # Fallback retrieval
    scored_chunks = []

    for chunk in _chunk_text(
        context_text,
        chunk_size=400,
        overlap=50
    ):

        score = 0

        lower_chunk = chunk.lower()

        keywords = [
            target_role.lower(),

            *[
                k.lower()
                for k in job_requirements
            ],

            *[
                skill.lower()
                for skill in _as_list(
                    resume.get("skills", [])
                )
            ],
        ]

        for keyword in keywords:

            if keyword and keyword in lower_chunk:
                score += 1

        if score > 0 or not scored_chunks:

            scored_chunks.append(
                (score, chunk)
            )

    ranked = [
        chunk
        for _, chunk in sorted(
            scored_chunks,
            key=lambda item: item[0],
            reverse=True
        )[:top_k]
    ]

    return ranked or [
        context_text[:2000]
    ]


# ============================================================
# FALLBACK CAREER GUIDANCE
# ============================================================

def _fallback_career_guidance(
    resume: Dict[str, Any],
    target_role: str,
    job_description: str,
    job_requirements: List[str],
    match_percentage: int,
    guidance_error: str,
) -> Dict[str, Any]:

    resume_skills = _as_list(
        resume.get("skills", [])
    )

    experience = _as_text(
        resume.get("experience", [])
    )

    projects = _as_list(
        resume.get("projects", [])
    )

    role = target_role or "target role"

    missing_skills = _default_missing_skills(
        resume_skills,
        job_requirements
    )

    return {
        "triggered": match_percentage < 50,

        "fit_score": max(
            0,
            min(100, int(match_percentage))
        ),

        "career_role": role,

        "career_direction": "",

        "summary": guidance_error,

        "guidance_error": guidance_error,

        "guidance_source": "fallback",

        "missing_skills": missing_skills,

        "roadmap": [],

        "certifications": [],

        "project_ideas": [],

        "improvement_advice": [],

        "retrieved_context": {

            "resume_summary": _as_text(
                resume.get("summary", [])
            ),

            "experience": experience,

            "projects": projects[:5],

            "target_role": role,

            "job_description_excerpt": (
                job_description[:500]
                if job_description
                else "No job description provided."
            ),

            "job_requirements": job_requirements[:10],
        },
    }


# ============================================================
# GEMINI CAREER GUIDANCE
# ============================================================

def _generate_guidance_with_llm(
    resume: Dict[str, Any],
    target_role: str,
    job_description: str,
    job_requirements: List[str],
    match_percentage: int,
    retrieved_context: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:

    # --------------------------------------------------------
    # GEMINI API CONFIGURATION
    # --------------------------------------------------------

    gemini_api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or GEMINI_API_KEY

    if not gemini_api_key:

        return {
            "guidance_error":
                "GEMINI_API_KEY is not configured "
                "in the AI service environment."
        }

    provider = "gemini"

    api_key = gemini_api_key

    model_name = _resolve_gemini_model()

    endpoint = f"{GEMINI_ENDPOINT}/{model_name}:generateContent?key={api_key}"

    # --------------------------------------------------------
    # IMPORTANT:
    # Only send 3 retrieved chunks.
    # Do NOT send the complete resume again.
    # This prevents HTTP 413 request-too-large errors.
    # --------------------------------------------------------

    context_chunks = (
        retrieved_context[:3]
        if retrieved_context
        else []
    )

    retrieval_text = "\n\n".join(
        context_chunks
    )

    if not retrieval_text:

        retrieval_text = (
            _resume_to_text(resume)[:5000]
        )

    # Limit job information
    short_job_description = (
        job_description[:4000]
        if job_description
        else "No job description provided."
    )

    short_requirements = [
        _clean_skill(req)
        for req in job_requirements[:15]
        if _clean_skill(req)
    ]

    # --------------------------------------------------------
    # PROMPT
    # --------------------------------------------------------

    prompt = f"""
You are an expert career coach and recruiter.

Analyze the candidate against the target job.

TARGET ROLE:
{target_role}

CANDIDATE FIT SCORE:
{match_percentage}

RETRIEVED RESUME/JOB EVIDENCE:
{retrieval_text}

JOB DESCRIPTION:
{short_job_description}

JOB REQUIREMENTS:
{json.dumps(short_requirements)}

Use only the evidence provided above.

Do not invent experience, skills, education,
certifications, achievements, or job requirements.

Return valid JSON only.

Use exactly these keys:

{{
    "triggered": true,
    "fit_score": 0,
    "career_role": "",
    "career_direction": "",
    "summary": "",
    "missing_skills": [],
    "roadmap": [],
    "certifications": [],
    "project_ideas": [],
    "improvement_advice": [],
    "retrieved_context": {{}}
}}

Rules:

1. triggered must be true when fit_score is below 50,
   otherwise false.

2. fit_score must use the supplied candidate fit score.

3. career_role must be the target role.

4. career_direction should explain a realistic career
   progression from the candidate's current strengths
   toward the target role.

5. summary should briefly compare the candidate's
   resume with the job.

6. missing_skills must contain up to 6 actual missing
   skills required by the target role.

7. Only return skill names in missing_skills.

8. roadmap must contain 4 to 6 ordered milestones.

9. certifications should contain only relevant
   certifications. Use [] if none are appropriate.

10. project_ideas should contain practical projects
    that help develop missing skills.

11. improvement_advice must contain up to 3 useful
    recommendations.

12. retrieved_context must be an object containing:

    resume_summary
    experience
    projects
    target_role
    job_description_excerpt
    job_requirements

13. Do not return company names, locations,
    job-description sentences, or experience metadata
    inside missing_skills.

14. If information is insufficient, say so instead
    of inventing information.

Return JSON only.
"""

    # --------------------------------------------------------
    # GEMINI REQUEST
    # --------------------------------------------------------

    request_body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.3,
            "topP": 0.9,
            "responseMimeType": "application/json",
        },
    }).encode("utf-8")
    headers = {"Content-Type": "application/json"}

    # --------------------------------------------------------
    # API CALL
    # --------------------------------------------------------

    try:

        request = Request(
            endpoint,
            data=request_body,
            headers=headers,
            method="POST"
        )

        with urlopen(
            request,
            timeout=45
        ) as response:

            payload = json.loads(
                response.read().decode("utf-8")
            )

        # ----------------------------------------------------
        # GEMINI RESPONSE
        # ----------------------------------------------------

        response_text = payload["candidates"][0]["content"]["parts"][0]["text"]

        generated = _extract_model_json_text(
            response_text
        )

        if not isinstance(
            generated,
            dict
        ):

            return {
                "guidance_error":
                    "Gemini returned an invalid "
                    "career-guidance response."
            }

        # ----------------------------------------------------
        # VALIDATE STRING FIELDS
        # ----------------------------------------------------

        required_strings = (
            "career_role",
            "career_direction",
            "summary",
        )

        for key in required_strings:

            if not isinstance(
                generated.get(key),
                str
            ):

                return {
                    "guidance_error":
                        "Gemini returned incomplete "
                        "career guidance."
                }

        # ----------------------------------------------------
        # VALIDATE LIST FIELDS
        # ----------------------------------------------------

        required_lists = (
            "missing_skills",
            "roadmap",
            "certifications",
            "project_ideas",
            "improvement_advice",
        )

        for key in required_lists:

            if not isinstance(
                generated.get(key),
                list
            ):

                return {
                    "guidance_error":
                        "Gemini returned incomplete "
                        "career guidance."
                }

        # ----------------------------------------------------
        # VALIDATE RETRIEVED CONTEXT
        # ----------------------------------------------------

        if not isinstance(
            generated.get(
                "retrieved_context"
            ),
            dict
        ):

            return {
                "guidance_error":
                    "Gemini returned incomplete "
                    "retrieved context."
            }

        # ----------------------------------------------------
        # VALIDATE LIST ITEMS
        # ----------------------------------------------------

        for key in required_lists:

            if any(
                not isinstance(item, str)
                for item in generated[key]
            ):

                return {
                    "guidance_error":
                        "Gemini returned invalid "
                        "career-guidance data."
                }

        generated["guidance_provider"] = provider

        return generated

    # ========================================================
    # HTTP ERRORS
    # ========================================================

    except HTTPError as error:

        response_body = error.read().decode(
            "utf-8",
            errors="replace"
        )

        print(f"Gemini HTTP {error.code}.")

        try:

            error_payload = json.loads(
                response_body
            )

            error_details = error_payload.get(
                "error",
                error_payload
            )

            error_code = str(
                error_details.get(
                    "code",
                    ""
                )
            )

            error_detail = str(
                error_details.get(
                    "message",
                    ""
                )
            )

        except (
            ValueError,
            AttributeError
        ):

            error_code = ""

            error_detail = response_body[:300]

        # ----------------------------------------------------
        # 413 REQUEST TOO LARGE
        # ----------------------------------------------------

        if error.code == 413:

            message = (
                "Gemini request is too large (HTTP 413). "
                "The resume/job context sent to Gemini "
                "is too large. Reduce retrieved context."
            )

        # ----------------------------------------------------
        # 429 RATE LIMIT
        # ----------------------------------------------------

        elif error.code == 429:

            message = (
                "Gemini quota or rate limit reached "
                "(HTTP 429). Please wait and retry."
            )

        # ----------------------------------------------------
        # 401 API KEY
        # ----------------------------------------------------

        elif error.code == 401:

            message = (
                "Gemini rejected the API key "
                "(HTTP 401). Check GEMINI_API_KEY."
            )

        # ----------------------------------------------------
        # 404 MODEL
        # ----------------------------------------------------

        elif (
            error.code == 404
            and error_code == "model_not_found"
        ):

            message = (
                f"Gemini model '{model_name}' "
                "is unavailable to this account."
            )

        # ----------------------------------------------------
        # 403
        # ----------------------------------------------------

        elif error.code == 403:

            message = (
                "Gemini denied access (HTTP 403). "
                "Check API key permissions and model access."
            )

        # ----------------------------------------------------
        # OTHER
        # ----------------------------------------------------

        else:

            message = (
                f"Gemini request failed with HTTP "
                f"{error.code}."
            )

        if error_detail:

            print(
                f"{message} "
                f"Provider detail: "
                f"{error_detail[:300]}"
            )

        else:

            print(message)

        return {
            "guidance_error": message
        }

    # ========================================================
    # NETWORK ERROR
    # ========================================================

    except URLError as error:

        reason = (
            error.reason
            if isinstance(
                error.reason,
                str
            )
            else type(
                error.reason
            ).__name__
        )

        message = (
            f"Gemini network request failed "
            f"({reason}). Check connectivity and retry."
        )

        print(message)

        return {
            "guidance_error": message
        }

    # ========================================================
    # OTHER ERRORS
    # ========================================================

    except Exception as error:

        message = (
            f"Gemini returned an unusable response "
            f"({type(error).__name__}). "
            f"Please retry."
        )

        print(message)

        return {
            "guidance_error": message
        }


# ============================================================
# MAIN CAREER GUIDANCE FUNCTION
# ============================================================

def generate_career_guidance(
    resume: Dict[str, Any],
    target_role: str = "",
    job_description: str = "",
    job_requirements: Optional[List[str]] = None,
    match_percentage: Optional[int] = None,
) -> Dict[str, Any]:

    target_role = (
        target_role or "target role"
    ).strip()

    requirements = _as_list(
        job_requirements
    )

    fit_score = (
        int(match_percentage)
        if isinstance(
            match_percentage,
            (int, float)
        )
        else 40
    )

    fit_score = max(
        0,
        min(100, fit_score)
    )

    if fit_score >= 50:
        return _fallback_career_guidance(
            resume,
            target_role,
            job_description,
            requirements,
            fit_score,
            "Career guidance is not generated for fit scores of 50% or higher.",
        )

    # --------------------------------------------------------
    # RAG RETRIEVAL
    # --------------------------------------------------------

    retrieved_context = _retrieve_relevant_context(
        resume,
        target_role,
        job_description,
        requirements,
        top_k=3
    )

    # --------------------------------------------------------
    # GEMINI GENERATION
    # --------------------------------------------------------

    guidance = _generate_guidance_with_llm(
        resume,
        target_role,
        job_description,
        requirements,
        fit_score,
        retrieved_context=retrieved_context,
    )

    # --------------------------------------------------------
    # FALLBACK
    # --------------------------------------------------------

    if guidance and guidance.get(
        "guidance_error"
    ):

        return _fallback_career_guidance(
            resume,
            target_role,
            job_description,
            requirements,
            fit_score,
            guidance["guidance_error"]
        )

    # --------------------------------------------------------
    # SUCCESS
    # --------------------------------------------------------

    if guidance:

        guidance["triggered"] = (
            fit_score < 50
        )

        guidance["fit_score"] = fit_score

        guidance["career_role"] = target_role

        guidance["guidance_source"] = (
            guidance.pop(
                "guidance_provider",
                "gemini"
            )
        )

        # Keep response context small
        guidance["retrieved_context"] = {

            "resume_summary": _as_text(
                resume.get("summary", [])
            )[:2000],

            "experience": _as_text(
                resume.get("experience", [])
            )[:3000],

            "projects": _as_list(
                resume.get("projects", [])
            )[:5],

            "target_role": target_role,

            "job_description_excerpt": (
                job_description[:500]
                if job_description
                else ""
            ),

            "job_requirements": requirements[:10],

            "retrieved_evidence": (
                retrieved_context[:3]
            ),
        }

        return guidance

    # --------------------------------------------------------
    # FINAL FALLBACK
    # --------------------------------------------------------

    return _fallback_career_guidance(
        resume,
        target_role,
        job_description,
        requirements,
        fit_score,
        "Gemini did not return career guidance. "
        "Check the AI service logs and retry.",
    )
