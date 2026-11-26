import React, { useEffect, useMemo, useState } from "react";
import { FaArrowRight, FaBookOpen, FaChevronRight, FaCompass, FaPlay, FaRedo } from "react-icons/fa";
import { useNavigate } from "react-router-dom";
import { WorkspaceSidebar } from "./Jobs";
import { generateCareerGuidance } from "../services/resumeService";
import "../css/Workspace.css";

const fallbackPaths = [
  { title: "Frontend Engineer", fit: "82%", detail: "Strong match · 3 skills to grow", color: "blue" },
  { title: "Product Designer", fit: "68%", detail: "Good foundation · build your portfolio", color: "orange" },
  { title: "Full-stack Developer", fit: "61%", detail: "Promising path · deepen backend skills", color: "green" },
];

const clampScore = (value) => Math.max(0, Math.min(100, Number(value) || 0));

function CareerGuidance() {
  const navigate = useNavigate();
  const [activePath, setActivePath] = useState(0);
  const [roadmapExpanded, setRoadmapExpanded] = useState(false);
  const [guidance, setGuidance] = useState(null);
  const [matches, setMatches] = useState([]);
  const [loading, setLoading] = useState(true);

  const loadGuidance = async (selectedJob = null) => {
    setLoading(true);
    setGuidance(null);
    try {
      const savedResume = localStorage.getItem("gigcraft_extracted_resume");
      const savedJob = localStorage.getItem("gigcraft_best_match");
      const savedMatches = localStorage.getItem("gigcraft_recommended_jobs");

      const resume = savedResume ? JSON.parse(savedResume) : null;
      const job = selectedJob || (savedJob ? JSON.parse(savedJob) : null);
      const recommendedJobs = savedMatches ? JSON.parse(savedMatches) : [];

      let nextGuidance = null;
      let nextMatches = Array.isArray(recommendedJobs) ? recommendedJobs : [];

      if (resume || job) {
        const result = await generateCareerGuidance({
          resume: resume || {},
          targetRole: job?.job_title || job?.title || "Target role",
          jobDescription: job?.job_description || job?.description || "",
          jobRequirements: Array.isArray(job?.job_requirements)
            ? job.job_requirements
            : (Array.isArray(job?.required_skills) ? job.required_skills : []),
          matchPercentage: Number(job?.match_percentage ?? 40),
        });
        nextGuidance = result || nextGuidance;
      }

      if (!nextMatches.length && job) {
        nextMatches = [job];
      }

      setMatches(nextMatches);
      setGuidance(nextGuidance);
      if (!selectedJob) setActivePath(0);
    } catch (error) {
      console.error("Failed to load career guidance:", error);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadGuidance();
  }, []);

  const logout = () => {
    localStorage.removeItem("isAuthenticated");
    localStorage.removeItem("authUser");
    navigate("/login");
  };

  const rolePaths = useMemo(() => {
    const jobList = Array.isArray(matches) && matches.length > 0
      ? [...matches].sort((a, b) => clampScore(b.match_percentage) - clampScore(a.match_percentage))
      : fallbackPaths;

    return jobList.map((job, index) => {
      if (typeof job === "object" && job !== null && (job.job_title || job.title)) {
        const title = job.job_title || job.title;
        const fit = `${clampScore(job.match_percentage)}%`;
        const detail = job.matched_skills?.length
          ? `Strong match · ${Math.min(3, job.matched_skills.length)} key skills`
          : "Profile fit based on your resume";
        return { title, fit, detail, color: ["blue", "orange", "green"][index % 3] };
      }

      return {
        title: job.title,
        fit: job.fit,
        detail: job.detail,
        color: job.color,
      };
    }).slice(0, 3);
  }, [matches]);

  const guidanceData = guidance || {};
  const guidanceError = guidanceData.guidance_error || "";
  const guidanceProvider = guidanceError.toLowerCase().startsWith("groq") || guidanceData.guidance_source === "groq"
    ? "Groq"
    : guidanceData.guidance_source === "gemini" || guidanceError.toLowerCase().startsWith("gemini")
      ? "Gemini"
      : "AI provider";
  const quotaDetailsUrl = guidanceProvider === "Groq"
    ? "https://console.groq.com/docs/rate-limits"
    : "https://ai.google.dev/gemini-api/docs/rate-limits";
  const unavailableAdviceMessage = guidanceError.includes("429")
    ? `Restore ${guidanceProvider} quota to generate job-specific skill recommendations.`
    : guidanceError
      ? `Skill recommendations are unavailable from ${guidanceProvider}. See the error above.`
      : guidanceData.summary || "No skill-gap analysis is available.";
  const missingSkills = Array.isArray(guidanceData.missing_skills) ? guidanceData.missing_skills : [];
  const fitScore = clampScore(guidanceData.fit_score);
  const roadmapSteps = Array.isArray(guidanceData.roadmap) ? guidanceData.roadmap : [];

  const visibleRoadmapSteps = roadmapExpanded ? roadmapSteps : roadmapSteps.slice(0, 3);

  return (
    <section className="dashboard-page">
      <WorkspaceSidebar active="/career-guidance" navigate={navigate} onLogout={logout} />
      <main className="dashboard-main workspace-main">
        <div className="workspace-heading">
          <div>
            <span className="eyebrow">Career compass</span>
            <h1>A clearer route to your next role.</h1>
            <p>Use your profile to compare career paths, close skill gaps, and keep momentum.</p>
          </div>
          <button className="dash-primary-btn" onClick={loadGuidance}>
            <FaRedo /> Refresh guidance
          </button>
        </div>

        <section className="guidance-hero">
          <div>
            <span className="step-label">Skill gaps to close</span>
            <h2>Missing skills to build</h2>
            <p>{guidanceData.career_direction || (guidanceError ? "Personalized career direction is unavailable." : guidanceData.summary || (loading ? "Analyzing your resume and selected role..." : "Career direction is unavailable."))}</p>
            {guidanceError && (
              <div className="guidance-error" role="alert">
                <span>{guidanceError}</span>
                {guidanceError.includes("429") && <a href={quotaDetailsUrl} target="_blank" rel="noreferrer">{guidanceProvider} quota details</a>}
              </div>
            )}
            <div className="guidance-progress">
              <span style={{ width: `${fitScore}%` }} />
            </div>
            <small>{fitScore}% profile alignment</small>
          </div>
          <div className="big-fit">
            {fitScore}
            <small>% fit</small>
          </div>
        </section>

        <div className="guidance-grid">
          <section className="studio-card">
            <div className="card-title">
              <div>
                <span className="eyebrow">Explore paths</span>
                <h2>Roles that suit your profile</h2>
              </div>
              <FaCompass className="accent-icon" />
            </div>

            <div className="path-list">
              {rolePaths.map((path, index) => (
                <button
                  className={`path-item ${activePath === index ? "active" : ""}`}
                  key={`${path.title}-${index}`}
                  onClick={() => {
                    setActivePath(index);
                    const selectedJob = [...matches]
                      .sort((a, b) => clampScore(b.match_percentage) - clampScore(a.match_percentage))[index];
                    if (selectedJob) loadGuidance(selectedJob);
                  }}
                >
                  <span className={`path-icon ${path.color}`}><FaCompass /></span>
                  <span>
                    <strong>{path.title}</strong>
                    <small>{path.detail}</small>
                  </span>
                  <b>{path.fit}</b>
                  <FaChevronRight />
                </button>
              ))}
            </div>
          </section>

          <section className="studio-card">
            <div className="card-title">
              <div>
                <span className="eyebrow">Your skill gap</span>
                <h2>Next skills to build</h2>
              </div>
              <FaBookOpen className="accent-icon" />
            </div>

            <div className="gap-list">
              {missingSkills.length ? missingSkills.map((item, index) => (
                  <div key={`${item}-${index}`}>
                    <span className="gap-number">{String(index + 1).padStart(2, "0")}</span>
                    <span>
                      <strong>{item}</strong>
                      <small>Gemini recommendation</small>
                    </span>
                    <FaArrowRight />
                  </div>
                )) : <p>{loading ? "Analyzing your role-specific skill gaps..." : unavailableAdviceMessage}</p>}
            </div>
            <button className="text-button guidance-link">
              See full skill analysis <FaArrowRight />
            </button>
          </section>
        </div>

        <section className="roadmap-section">
          <div className="card-title">
            <div>
              <span className="eyebrow">A practical roadmap</span>
              <h2>Your next 30 days</h2>
            </div>
            <button className="dash-secondary-btn" onClick={() => setRoadmapExpanded((value) => !value)}>
              <FaPlay /> {roadmapExpanded ? "Hide roadmap" : "Start roadmap"}
            </button>
          </div>

          <div className="roadmap-steps">
            {visibleRoadmapSteps.map((step, index) => {
              const stepText = step.replace(/\.$/, "");
              return (
                <div className={`roadmap-step ${index === 0 ? "complete" : index === 1 ? "current" : ""}`} key={`${stepText}-${index}`}>
                  <small>Week {index + 1}</small>
                  <strong>{stepText.length > 60 ? `${stepText.slice(0, 60)}...` : stepText}</strong>
                  <p>{step}</p>
                </div>
              );
            })}
            {!roadmapSteps.length && <p>{loading ? "Building your personalized learning roadmap..." : guidanceError ? `Restore ${guidanceProvider} quota to generate a personalized roadmap.` : guidanceData.summary || "No personalized roadmap is available."}</p>}
          </div>
        </section>

        {loading && <div style={{ padding: "20px", color: "#666" }}>Generating tailored career guidance...</div>}
      </main>
    </section>
  );
}

export default CareerGuidance;