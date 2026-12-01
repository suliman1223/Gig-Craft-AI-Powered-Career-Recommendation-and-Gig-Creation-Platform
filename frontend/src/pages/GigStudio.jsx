import React, { useState } from "react";
import { FaArrowRight, FaCheckCircle, FaImage, FaLightbulb, FaMagic, FaPlus, FaTag } from "react-icons/fa";
import { useNavigate } from "react-router-dom";
import { WorkspaceSidebar } from "./Jobs";
import { generateGig } from "../services/resumeService";
import "../css/Workspace.css";

const starterSkills = ["React", "JavaScript", "Node.js", "UI design"];

const inferExperienceLevel = (resume) => {
  if (resume?.experience_level && ["beginner", "intermediate", "advanced"].includes(resume.experience_level)) {
    return resume.experience_level;
  }

  const experienceText = [resume?.experience, resume?.summary]
    .flatMap((value) => Array.isArray(value) ? value : [value || ""])
    .join(" ")
    .toLowerCase();

  if (["senior", "lead", "principal", "architect"].some((term) => experienceText.includes(term))) {
    return "advanced";
  }
  if (["intern", "student", "junior", "entry level"].some((term) => experienceText.includes(term))) {
    return "beginner";
  }
  return experienceText.trim() ? "intermediate" : "beginner";
};

const experienceLabel = (level) => level === "beginner" ? "Basic" : level.charAt(0).toUpperCase() + level.slice(1);

function GigStudio() {
  const navigate = useNavigate();
  const [resume] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("gigcraft_extracted_resume")) || null;
    } catch {
      return null;
    }
  });
  const getNormalizedResumeSkills = () => {
    const values = Array.isArray(resume?.selected_skills)
      ? resume.selected_skills
      : Array.isArray(resume?.skills)
        ? resume.skills
        : [];
    return values
      .map((skill) => (typeof skill === "string" ? skill : skill?.name || ""))
      .filter(Boolean);
  };
  const [selectedSkills, setSelectedSkills] = useState(() => getNormalizedResumeSkills().slice(0, 3));
  const [experienceLevel, setExperienceLevel] = useState(() => inferExperienceLevel(resume));
  const [gigTitle, setGigTitle] = useState("Generate a gig from your extracted resume");
  const [gigDescription, setGigDescription] = useState("");
  const [gigImage, setGigImage] = useState("");
  const [gig, setGig] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const logout = () => { localStorage.removeItem("isAuthenticated"); localStorage.removeItem("authUser"); navigate("/login"); };
  const toggleSkill = (skill) => setSelectedSkills((current) => current.includes(skill) ? current.filter((item) => item !== skill) : [...current, skill]);
  const handleGigImageChange = (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setGigImage(reader.result);
    reader.readAsDataURL(file);
  };
  const handleGenerateGig = async () => {
    if (!resume) {
      setError("Extract your CV from the Dashboard, then return here to generate the gig.");
      return;
    }

    try {
      setLoading(true);
      setError("");
      if (selectedSkills.length === 0) {
        throw new Error("Select at least one skill from your extracted resume.");
      }
      const generatedGig = await generateGig(resume, selectedSkills, experienceLevel);
      if (generatedGig.error) throw new Error(generatedGig.error);
      setGig(generatedGig);
      setGigTitle(generatedGig.title);
      setGigDescription(generatedGig.description);
    } catch (generationError) {
      setError(generationError.response?.data?.message || generationError.message || "Gig generation failed.");
    } finally {
      setLoading(false);
    }
  };
  return <section className="dashboard-page"><WorkspaceSidebar active="/gig-studio" navigate={navigate} onLogout={logout} /><main className="dashboard-main workspace-main">
    <div className="workspace-heading"><div><span className="eyebrow">Freelance toolkit</span><h1>Turn your skills into a service.</h1><p>Generate a gig directly from the resume you extracted.</p></div><span className="draft-status">{resume ? "Resume loaded" : "Resume required"}</span></div>
    {error && <div className="gig-error">{error}</div>}
    <div className="gig-layout">
      <section className="studio-card gig-form">
        <div className="card-title"><div><span className="step-label">01 · Define your offer</span><h2>What do you want to sell?</h2></div><FaMagic className="accent-icon" /></div>
        <label>Skills from extracted resume</label>
        <div className="skill-picker">{(resume?.skills || [...starterSkills, "API integration", "Landing pages"]).map((skill) => <button type="button" className={selectedSkills.includes(skill) ? "selected" : ""} key={skill} onClick={() => toggleSkill(skill)}>{selectedSkills.includes(skill) ? <FaCheckCircle /> : <FaPlus />} {skill}</button>)}</div>
        <small>{selectedSkills.length} skill{selectedSkills.length === 1 ? "" : "s"} selected</small>
        <label htmlFor="experience-level">Experience for this gig</label>
        <select id="experience-level" value={experienceLevel} onChange={(event) => setExperienceLevel(event.target.value)}><option value="beginner">Basic</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select>
        <label htmlFor="gig-image">Gig cover image</label>
        <label htmlFor="gig-image" className="gig-image-picker"><FaImage /><span>{gigImage ? "Change cover image" : "Upload a meaningful cover image"}</span><input id="gig-image" type="file" accept="image/png,image/jpeg,image/webp" onChange={handleGigImageChange} /></label>
        <label htmlFor="gig-title">Gig title</label><input id="gig-title" value={gigTitle} onChange={(event) => setGigTitle(event.target.value)} />
        <label htmlFor="gig-description">Describe your service</label><textarea id="gig-description" rows="6" value={gigDescription} onChange={(event) => setGigDescription(event.target.value)} placeholder="Click Generate Gig to create this from your extracted resume" />
        <button className="dash-primary-btn generate-btn" onClick={handleGenerateGig} disabled={loading}><FaMagic /> {loading ? "Generating with Gemini..." : "Generate gig with Gemini"} <FaArrowRight /></button>
      </section>
      <aside className="studio-card gig-preview"><div className="preview-top"><span>Live preview</span><span className="preview-dot">{gig ? "● Generated" : "● Waiting"}</span></div><div className={`gig-cover${gigImage ? " has-image" : ""}`} style={gigImage ? { backgroundImage: `linear-gradient(90deg, rgba(16, 42, 67, .92), rgba(16, 42, 67, .3)), url(${gigImage})` } : undefined}><span>GC</span><div><small>{gig?.category?.toUpperCase() || "RESUME-BASED SERVICE"}</small><strong>{gig ? "Your skills, packaged clearly." : "Choose your skills to build your gig."}</strong></div></div><h2>{gigTitle}</h2><p>{gigDescription || "Your generated gig description will appear here."}</p><div className="preview-tags">{selectedSkills.map((skill) => <span key={skill}><FaTag /> {skill}</span>)}</div><div className="price-row"><div><small>{gig ? `${experienceLabel(gig.experience_level)} experience` : "Formula price range"}</small><strong>{gig ? `$${gig.price.minimum} - $${gig.price.maximum}` : "Not calculated"}</strong></div><span>{gig ? `Recommended $${gig.price.recommended}` : "Generate from CV"}</span></div></aside>
    </div>
    <div className="gig-tips"><FaLightbulb /><div><strong>Make it easy to say yes</strong><p>Specific outcomes perform better than broad promises. Lead with what the client will have when the project is complete.</p></div><button className="text-button">View examples <FaArrowRight /></button></div>
  </main></section>;
}

export default GigStudio;