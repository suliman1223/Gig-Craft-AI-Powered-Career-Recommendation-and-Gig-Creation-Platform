import React, { useEffect, useState } from "react";
import axios from "axios";
import { FaArrowRight, FaBriefcase, FaFilter, FaMapMarkerAlt, FaSearch } from "react-icons/fa";
import { useNavigate } from "react-router-dom";
import { API_URL } from "../config";
import "../css/Workspace.css";

function WorkspaceSidebar({ active, navigate, onLogout }) {
  const items = [["Dashboard", "/dashboard"], ["Job matches", "/jobs"], ["Gig studio", "/gig-studio"], ["Career guidance", "/career-guidance"], ["Profile", "/profile"]];
  return <aside className="dashboard-sidebar workspace-sidebar">
    <div>
      <div className="sidebar-logo"><h2>GigCraft AI</h2><p>Your career workspace</p></div>
      <nav className="sidebar-menu">{items.map(([label, path]) => <button key={path} className={active === path ? "active" : ""} onClick={() => navigate(path)}>{label}</button>)}</nav>
    </div>
    <button className="logout-btn" onClick={onLogout}>Log out</button>
  </aside>;
}

function Jobs() {
  const navigate = useNavigate();
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);

  const logout = () => { localStorage.removeItem("isAuthenticated"); localStorage.removeItem("authUser"); navigate("/login"); };

  useEffect(() => {
    const loadJobs = async () => {
      try {
        const cachedJobs = localStorage.getItem("gigcraft_recommended_jobs");
        if (cachedJobs) {
          const parsed = JSON.parse(cachedJobs);
          if (Array.isArray(parsed) && parsed.length > 0) {
            setJobs(parsed);
            setLoading(false);
            return;
          }
        }

        const response = await axios.post(`${API_URL}/jobs/recommend`, {}, { withCredentials: true });
        const recommendedJobs = response?.data?.recommended_jobs || [];
        setJobs(recommendedJobs);
        if (recommendedJobs.length > 0) {
          localStorage.setItem("gigcraft_recommended_jobs", JSON.stringify(recommendedJobs));
        }
      } catch (error) {
        console.error("Failed to load recommended jobs:", error);
        setJobs([]);
      } finally {
        setLoading(false);
      }
    };

    loadJobs();
  }, []);

  const normalizedJobs = jobs.map((job, index) => {
    const title = job.job_title || job.title || `Recommended Role ${index + 1}`;
    const company = job.company || job.employer || job.organization || "Company";
    const location = job.location || "Remote";
    const type = job.type || job.job_type || "Full-time";
    const score = Math.max(0, Math.min(100, Number(job.match_percentage ?? job.score ?? 0)));
    const skills = Array.isArray(job.matched_skills)
      ? job.matched_skills
      : Array.isArray(job.skills)
        ? job.skills
        : [];

    return {
      title,
      company,
      location,
      type,
      score,
      skills,
    };
  });

  return <section className="dashboard-page"><WorkspaceSidebar active="/jobs" navigate={navigate} onLogout={logout} /><main className="dashboard-main workspace-main">
    <div className="workspace-heading"><div><span className="eyebrow">Opportunity board</span><h1>Find work that fits you.</h1><p>Explore roles ranked by your skills, experience, and career direction.</p></div><button className="dash-primary-btn" onClick={() => navigate("/career-guidance")}>Plan my next step <FaArrowRight /></button></div>
    <div className="job-search"><div className="search-field"><FaSearch /><input placeholder="Search roles, skills, or companies" /></div><button className="filter-btn"><FaFilter /> Filters</button></div>
    <div className="jobs-toolbar"><strong>{loading ? "Loading..." : `${normalizedJobs.length} opportunities`}</strong><span>Best match first</span></div>
    <div className="workspace-job-list">
      {loading ? (
        <div style={{ padding: "24px", color: "#64748b" }}>Loading recommended jobs from your CV...</div>
      ) : normalizedJobs.length === 0 ? (
        <div style={{ padding: "24px", color: "#64748b" }}>No recommended jobs found yet. Upload or reprocess your CV to generate matches.</div>
      ) : normalizedJobs.map((job) => (
        <article className="workspace-job-card" key={`${job.title}-${job.company}`}>
          <div className="company-mark"><FaBriefcase /></div>
          <div className="workspace-job-content">
            <div className="workspace-job-title">
              <div><h2>{job.title}</h2><p>{job.company}</p></div>
              <span className="match-pill">{job.score}% match</span>
            </div>
            <div className="job-meta"><span><FaMapMarkerAlt /> {job.location}</span><span>{job.type}</span></div>
            <div className="skill-tags">{job.skills.map((skill) => <span className="matched" key={`${job.title}-${skill}`}>{skill}</span>)}</div>
          </div>
          <button className="icon-action" aria-label={`View ${job.title}`}><FaArrowRight /></button>
        </article>
      ))}
    </div>
  </main></section>;
}

export { WorkspaceSidebar };
export default Jobs;