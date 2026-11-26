

def test_gemini_31_pro_alias_resolves_to_supported_preview_model():
    with patch.dict(career_guidance.os.environ, {"GEMINI_MODEL": "gemini-3.1-pro"}, clear=True):
        assert career_guidance._resolve_gemini_model() == "gemini-3.1-pro-preview"
import json
from unittest.mock import MagicMock, patch

import career_guidance
import gig_generation
from gig_generation import generate_gig_from_resume


def test_uiux_role_is_detected_from_selected_skills():
    resume = {
        "summary": "AI product engineer focused on deep learning and LLM integrations.",
        "skills": ["Deep Learning", "Hugging Face Transformers", "LangChain", "Figma", "UI/UX Design"],
        "selected_skills": ["Deep Learning", "Hugging Face Transformers", "LangChain", "Figma", "UI/UX Design"],
        "experience": ["Built AI-powered workflows and product prototypes."],
        "projects": [],
    }

    fake_gemini_gig = {
        "title": "AI-powered UI/UX Design for Web Applications",
        "description": "Create user-friendly interfaces using Figma and UI/UX design principles.",
        "category": "UI/UX Design",
        "tags": ["UI/UX Design", "Figma", "Deep Learning"],
    }

    with patch.dict(gig_generation.os.environ, {
        "GEMINI_API_KEY": "demo-key",
        "GEMINI_MODEL": "gemini-3.1-pro",
    }, clear=True):
        with patch("gig_generation._generate_gig_with_gemini", return_value=fake_gemini_gig):
            result = generate_gig_from_resume(resume)

    assert result["category"].lower() == "ui/ux design"
    assert "ui/ux" in result["description"].lower() or "ux" in result["description"].lower()


def test_generated_tags_are_limited_to_selected_resume_skills():
    resume = {
        "summary": "AI product engineer focused on deep learning and LLM integrations.",
        "skills": ["Deep Learning", "Hugging Face Transformers", "LangChain", "Figma", "UI/UX Design"],
        "selected_skills": ["Deep Learning", "Hugging Face Transformers", "LangChain", "Figma", "UI/UX Design"],
        "experience": ["Built AI-powered workflows and product prototypes."],
        "projects": [],
    }

    fake_gemini_gig = {
        "title": "AI-powered UI/UX Design for Web Applications",
        "description": "Create user-friendly interfaces using Figma and UI/UX design principles.",
        "category": "UI/UX Design",
        "tags": ["UI/UX Design", "Figma", "Web Development", "Design"],
    }

    with patch.dict(gig_generation.os.environ, {
        "GEMINI_API_KEY": "demo-key",
        "GEMINI_MODEL": "gemini-3.1-pro",
    }, clear=True):
        with patch("gig_generation._generate_gig_with_gemini", return_value=fake_gemini_gig):
            result = generate_gig_from_resume(resume)

    valid_names = {gig_generation._normalize_skill_name(skill) for skill in resume["selected_skills"]}
    assert {gig_generation._normalize_skill_name(tag) for tag in result["tags"]} <= valid_names


def test_gemini_gig_generation_uses_selected_resume_skills_and_valid_json():
    resume = {
        "summary": "Full-stack engineer building AI workflow automation.",
        "skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "React"],
        "selected_skills": ["Python", "FastAPI", "PostgreSQL"],
        "experience": ["Developed backend services and automation workflows."],
        "projects": [],
    }

    fake_gemini_payload = {
        "candidates": [{
            "content": {"parts": [{"text": json.dumps({
                "title": "I will build a Python automation backend for your product",
                "description": "I will help you with Python development using Python, FastAPI, PostgreSQL.",
                "category": "Python development",
                "tags": ["Python", "FastAPI", "PostgreSQL"],
            })}]}
        }
        ]
    }

    with patch.dict(gig_generation.os.environ, {
        "GEMINI_API_KEY": "demo-key",
        "GEMINI_MODEL": "gemini-3.1-pro",
    }, clear=True):
        with patch("gig_generation.urlopen") as mock_urlopen:
            mock_urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(fake_gemini_payload).encode("utf-8")
            result = gig_generation._generate_gig_with_gemini(resume, resume["selected_skills"], "intermediate")

    assert result["title"] == "I will build a Python automation backend for your product"
    assert result["category"] == "Python development"
    assert result["tags"] == ["Python", "FastAPI", "PostgreSQL"]


def test_career_guidance_uses_retrieval_context_before_gemini_call():
    resume = {
        "summary": "Data analyst with Python, SQL, and dashboard reporting experience.",
        "skills": ["Python", "SQL", "Power BI", "Excel"],
        "experience": ["Built dashboard reporting and KPI tracking systems."],
        "projects": ["Sales analytics dashboard for regional teams."],
    }

    expected = {
        "triggered": True,
        "fit_score": 42,
        "guidance_provider": "gemini",
        "career_role": "Data Analyst",
        "career_direction": "Build on SQL and dashboard experience toward experimentation-focused analytics.",
        "summary": "Gap in statistical modeling and experimentation.",
        "missing_skills": ["A/B testing", "Statistics"],
        "roadmap": ["Improve SQL and experimentation skills", "Build a market analysis project", "Practice analytics interviews"],
        "certifications": ["Google Data Analytics"],
        "project_ideas": ["Build a forecasting dashboard"],
        "improvement_advice": ["Add measurable KPIs"],
        "retrieved_context": {
            "resume_summary": resume["summary"],
            "experience": resume["experience"][0],
            "projects": resume["projects"],
            "target_role": "Data Analyst",
            "job_description_excerpt": "Data analyst role requiring SQL, experimentation, and dashboard storytelling.",
            "job_requirements": ["SQL", "Experimentation", "Dashboard storytelling"],
        },
    }

    with patch.dict(career_guidance.os.environ, {"GEMINI_API_KEY": "demo-key"}, clear=True):
        with patch("career_guidance._retrieve_relevant_context", return_value=["SQL skills", "Experiments and KPIs"]) as mock_retrieve:
            with patch("career_guidance._generate_guidance_with_llm", return_value=expected) as mock_gemini:
                result = career_guidance.generate_career_guidance(
                    resume=resume,
                    target_role="Data Analyst",
                    job_description="Data analyst role requiring SQL, experimentation, and dashboard storytelling.",
                    job_requirements=["SQL", "Experimentation", "Dashboard storytelling"],
                    match_percentage=42,
                )

    assert result["career_role"] == "Data Analyst"
    assert result["guidance_source"] == "gemini"
    assert result["retrieved_context"]["target_role"] == "Data Analyst"
    mock_retrieve.assert_called_once()
    mock_gemini.assert_called_once()


def test_gemini_provider_uses_configured_model_and_parses_json_response():
    generated = {
        "triggered": True,
        "fit_score": 30,
        "career_role": "DevOps Engineer",
        "career_direction": "Build from backend development toward infrastructure automation.",
        "summary": "The resume lacks operations skills.",
        "missing_skills": ["Docker", "Linux"],
        "roadmap": ["Learn Linux", "Use Docker", "Build CI/CD", "Deploy to cloud"],
        "certifications": [],
        "project_ideas": ["Deploy an API"],
        "improvement_advice": [],
        "retrieved_context": {},
    }
    response = MagicMock()
    response.__enter__.return_value = response
    response.read.return_value = json.dumps({
        "choices": [{"message": {"content": json.dumps(generated)}}],
    }).encode("utf-8")

    with patch.dict(career_guidance.os.environ, {
        "GEMINI_API_KEY": "test-gemini-key",
        "GEMINI_MODEL": "gemini-3.1-pro",
    }, clear=True):
        with patch("career_guidance.urlopen", return_value=response) as mock_urlopen:
            result = career_guidance._generate_guidance_with_llm(
                resume={"skills": ["Node.js"]},
                target_role="DevOps Engineer",
                job_description="Deploy services with containers.",
                job_requirements=["Docker", "Linux"],
                match_percentage=30,
                retrieved_context=["Resume has Node.js experience."],
            )

    request = mock_urlopen.call_args.args[0]
    request_body = json.loads(request.data)
    assert "/models/gemini-3.1-pro-preview:generateContent" in request.full_url
    assert request_body["generationConfig"]["responseMimeType"] == "application/json"
    assert result["missing_skills"] == ["Docker", "Linux"]


def test_career_guidance_returns_missing_skills_for_high_fit_scores():
    with patch.dict(career_guidance.os.environ, {}, clear=True):
        with patch("career_guidance._retrieve_relevant_context", return_value=[]):
            with patch("career_guidance._generate_guidance_with_llm", return_value=None):
                result = career_guidance.generate_career_guidance(
                    resume={"skills": ["React", "JavaScript"]},
                    target_role="Frontend Developer",
                    job_requirements=["React", "JavaScript", "TypeScript"],
                    match_percentage=75,
                )

    assert result["triggered"] is False
    assert result["missing_skills"] == ["TypeScript"]
    assert result["roadmap"] == []
    assert result["guidance_source"] == "fallback"


def test_career_guidance_fallback_does_not_invent_role_skills_or_roadmap():
    with patch.dict(career_guidance.os.environ, {}, clear=True):
        with patch("career_guidance._retrieve_relevant_context", return_value=[]):
            with patch("career_guidance._generate_guidance_with_llm", return_value=None):
                ai_result = career_guidance.generate_career_guidance(
                    resume={"skills": ["Machine Learning", "Deep Learning", "LLMs"]},
                    target_role="AI Developer",
                    match_percentage=30,
                )
                web_result = career_guidance.generate_career_guidance(
                    resume={"skills": ["JavaScript", "React"]},
                    target_role="Frontend Developer",
                    match_percentage=30,
                )

    assert ai_result["missing_skills"] == []
    assert web_result["missing_skills"] == []
    assert ai_result["roadmap"] == []
    assert web_result["roadmap"] == []
    assert ai_result["guidance_source"] == "fallback"
    assert web_result["guidance_source"] == "fallback"


def test_career_guidance_surfaces_gemini_quota_exhaustion_without_dummy_roadmap():
    quota_message = "Gemini quota or rate limit reached (HTTP 429). Check provider usage and billing, then retry."

    with patch("career_guidance._retrieve_relevant_context", return_value=[]):
        with patch("career_guidance._generate_guidance_with_llm", return_value={"guidance_error": quota_message}):
            result = career_guidance.generate_career_guidance(
                resume={"skills": ["Node.js"]},
                target_role="DevOps Engineer",
                job_requirements=["Docker"],
                match_percentage=30,
            )

    assert result["guidance_source"] == "fallback"
    assert result["guidance_error"] == quota_message
    assert result["summary"] == quota_message
    assert result["missing_skills"] == ["Docker"]
    assert result["roadmap"] == []
