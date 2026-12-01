import React, { useEffect, useRef, useState } from "react";
import axios from "axios";
import { FaArrowLeft, FaCamera, FaCheck, FaEdit, FaEnvelope, FaGithub, FaLinkedin, FaMapMarkerAlt } from "react-icons/fa";
import { useLocation, useNavigate } from "react-router-dom";
import { WorkspaceSidebar } from "./Jobs";
import { API_URL } from "../config";
import "../css/Workspace.css";

const valueToText = (value) => {
  if (value == null) return "";
  if (typeof value === "string") return value.trim();
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (typeof value === "object") {
    return (
      value.name ||
      value.title ||
      value.role ||
      value.degree ||
      value.company ||
      value.label ||
      JSON.stringify(value)
    ).trim();
  }
  return String(value).trim();
};

const normalizeList = (value) => {
  if (!value) return [];
  if (Array.isArray(value)) {
    return value
      .map((item) => valueToText(item))
      .filter(Boolean);
  }
  const text = valueToText(value);
  return text ? [text] : [];
};

const extractCvTitle = (resume, experience) => {
  const directTitle = resume?.cv_title || resume?.title;
  if (directTitle) return directTitle;
  const titlePattern = /\b(?:developer|engineer|designer|analyst|scientist|architect|manager|devops)\b/i;
  for (const item of experience) {
    const candidate = item.split(/\s*[|•,–—]\s*|\s+-\s+/, 1)[0].trim();
    if (candidate.length <= 80 && titlePattern.test(candidate)) return candidate;
  }
  return "CV title not found";
};

const extractCgpa = (resume, education) => {
  if (resume?.cgpa) return String(resume.cgpa);
  const text = education.join("\n");
  const label = String.raw`(?:C\.?\s*G\.?\s*P\.?\s*A\.?|G\.?\s*P\.?\s*A\.?|grade\s+point\s+average)`;
  const score = String.raw`(\d+(?:[.,]\d+)?(?:\s*(?:\/|out\s+of)\s*\d+(?:[.,]\d+)?)?)`;
  const patterns = [
    new RegExp(String.raw`(?<!\w)${label}(?!\w)(?:\s*\([^\n)]*\))?\s*[:=\-]?\s*${score}`, "i"),
    new RegExp(String.raw`(?<!\w)${score}\s*${label}(?!\w)`, "i"),
  ];
  const match = patterns.map((pattern) => text.match(pattern)).find(Boolean);
  return match
    ? match[1].replace(/\s+/g, "").replace(/,/g, ".").replace(/outof/i, "/")
    : "";
};

const sectionMatchStrength = (sectionItems, jobText) => {
  if (!sectionItems.length) return 0;
  if (!jobText) return Math.round(Math.min(sectionItems.length / 2, 1) * 100);
  const ignoredTerms = new Set([
    "about", "after", "also", "and", "are", "based", "build", "built", "can", "for", "from",
    "have", "into", "its", "more", "our", "over", "that", "the", "their", "this", "using",
    "with", "work", "working", "your",
  ]);
  const toTerms = (text) => new Set(
    text.toLowerCase().match(/[a-z0-9+#.]+/g)?.filter((term) => term.length > 2 && !ignoredTerms.has(term)) || []
  );
  const sectionTerms = toTerms(sectionItems.join(" "));
  const targetTerms = toTerms(jobText);
  if (!sectionTerms.size || !targetTerms.size) return 0;
  const overlap = [...sectionTerms].filter((term) => targetTerms.has(term)).length;
  return Math.round((overlap / sectionTerms.size) * 100);
};

const getProfileSnapshot = (serverData = null) => {
  try {
    const cachedResume = JSON.parse(localStorage.getItem("gigcraft_extracted_resume") || "null");
    const serverResume = serverData?.resume || {};
    const resume = serverData?.resume || cachedResume || {};
    const authUser = JSON.parse(localStorage.getItem("authUser") || "null") || {};
    const user = serverData?.user || authUser;

    const skills = normalizeList(resume?.skills || []);
    const education = normalizeList(resume?.education || []);
    const experience = normalizeList(resume?.experience || []);
    const projects = normalizeList(resume?.projects || []);
    const research = normalizeList(resume?.research || []);
    const summary = resume?.summary || "Your profile summary will appear here after you upload a CV.";
    const headline = extractCvTitle({ ...cachedResume, ...resume, cv_title: resume?.cv_title || cachedResume?.cv_title }, experience);
    const location = resume?.location || resume?.city || resume?.country || "";
    const cvEmail = valueToText(resume?.email || resume?.contact?.email);
    const email = cvEmail && !/^(?:your\.email@example\.com|email not found|not found in cv)$/i.test(cvEmail)
      ? cvEmail
      : "Not found in CV";
    const github = resume?.github && !/your-profile/i.test(resume.github)
      ? resume.github
      : (resume?.links?.github || "");
    const linkedin = resume?.linkedin && !/your-profile/i.test(resume.linkedin)
      ? resume.linkedin
      : (resume?.links?.linkedin || "");
    const phone = resume?.phone || resume?.contact?.phone || "";
    const certifications = normalizeList(resume?.certifications || []);
    const languages = normalizeList(resume?.languages || []);
    const storedJobs = JSON.parse(localStorage.getItem("gigcraft_recommended_jobs") || "[]");
    const resumeForStoredJobs = cachedResume || {};
    const storedJobsMatchResume = !serverData?.resume || (
      JSON.stringify(normalizeList(resumeForStoredJobs.skills)) === JSON.stringify(skills) &&
      String(resumeForStoredJobs.summary || "") === String(resume.summary || "")
    );
    const recommendedJobs = Array.isArray(serverData?.recommended_jobs) && serverData.recommended_jobs.length
      ? serverData.recommended_jobs
      : (storedJobsMatchResume && Array.isArray(storedJobs) ? storedJobs : []);
    const bestJob = recommendedJobs[0] || null;
    const jobText = bestJob
      ? `${bestJob.job_title || bestJob.title || ""} ${bestJob.job_description || bestJob.description || ""}`
      : "";
    const matchedSkills = normalizeList(bestJob?.matched_skills || []);
    const skillsStrength = skills.length
      ? Math.round((matchedSkills.length / Math.min(skills.length, 4)) * 100)
      : 0;
    const strengths = {
      skills: bestJob
        ? Math.min(100, skillsStrength)
        : Math.round(Math.min(skills.length / 5, 1) * 100),
      experience: sectionMatchStrength(experience, jobText),
      education: sectionMatchStrength(education, jobText),
      certifications: sectionMatchStrength(certifications, jobText),
    };
    const initials = (resume?.name && resume.name !== "Your Name" ? resume.name : user?.name || "Profile")
      .split(" ").slice(0, 2).map((part) => part[0]).join("").toUpperCase() || "P";

    return {
      fullName: resume?.name && resume.name !== "Your Name" ? resume.name : (user?.name || "Your Name"),
      profileImage: user?.profileImage || "",
      headline,
      location,
      email,
      phone,
      github,
      linkedin,
      summary,
      cgpa: extractCgpa({ cgpa: serverResume.cgpa || cachedResume?.cgpa }, education),
      skills,
      education,
      experience,
      projects,
      research,
      certifications,
      languages,
      strengths,
      bestJobTitle: bestJob?.job_title || bestJob?.title || "",
      bestJobMatch: Math.max(0, Math.min(100, Math.round(Number(bestJob?.match_percentage ?? bestJob?.score ?? 0)))),
      hasBestJobMatch: Boolean(bestJob),
      initials,
    };
  } catch {
    return {
      fullName: "Your Name",
      headline: "Career-focused professional",
      location: "Pakistan",
      email: "Not found in CV",
      github: "",
      linkedin: "",
      summary: "Your profile summary will appear here after you upload a CV.",
      profileImage: "",
      phone: "",
      cgpa: "",
      skills: [],
      education: [],
      experience: [],
      projects: [],
      research: [],
      certifications: [],
      languages: [],
      strengths: { skills: 0, experience: 0, education: 0, certifications: 0 },
      bestJobTitle: "",
      bestJobMatch: 0,
      hasBestJobMatch: false,
      initials: "P",
    };
  }
};

function Profile() {
  const navigate = useNavigate();
  const location = useLocation();
  const fileInputRef = useRef(null);
  const [profileData, setProfileData] = useState(getProfileSnapshot);
  const [uploadingPhoto, setUploadingPhoto] = useState(false);
  const [photoError, setPhotoError] = useState("");
  const [isPhotoDropTarget, setIsPhotoDropTarget] = useState(false);
  const logout = () => { localStorage.removeItem("isAuthenticated"); localStorage.removeItem("authUser"); navigate("/login"); };

  useEffect(() => {
    let active = true;
    axios.get(`${API_URL}/resume/profile`, { withCredentials: true })
      .then(({ data }) => {
        if (!active) return;
        if (Array.isArray(data.recommended_jobs) && data.recommended_jobs.length) {
          setProfileData(getProfileSnapshot(data));
          return;
        }

        setProfileData(getProfileSnapshot(data));
        if (!data.resume) return;

        axios.post(`${API_URL}/jobs/recommend`, {}, { withCredentials: true })
          .then(({ data: recommendationData }) => {
            if (active) {
              setProfileData(getProfileSnapshot({
                ...data,
                recommended_jobs: recommendationData.recommended_jobs || [],
              }));
            }
          })
          .catch((error) => {
            console.error("Failed to load profile job matches:", error);
          });
      })
      .catch((error) => {
        console.error("Failed to load profile from server:", error);
        if (active) setProfileData(getProfileSnapshot());
      });
    return () => { active = false; };
  }, [location.pathname]);

  const uploadProfilePhoto = async (file) => {
    if (!file) return;
    setPhotoError("");
    setUploadingPhoto(true);
    const formData = new FormData();
    formData.append("image", file);
    try {
      const { data } = await axios.post(`${API_URL}/resume/profile-image`, formData, { withCredentials: true });
      setProfileData((current) => ({ ...current, profileImage: data.profileImage }));
    } catch (error) {
      setPhotoError(error.response?.data?.message || "Profile photo upload failed.");
    } finally {
      setUploadingPhoto(false);
    }
  };

  const handlePhotoDrop = (event) => {
    event.preventDefault();
    setIsPhotoDropTarget(false);
    uploadProfilePhoto(event.dataTransfer.files?.[0]);
  };

  const topJobMatch = Math.max(0, Math.min(100, profileData.bestJobMatch));
  const strengthBars = [
    { key: "skills", label: "Skills", value: profileData.strengths.skills },
    { key: "experience", label: "Experience", value: profileData.strengths.experience },
    { key: "education", label: "Education", value: profileData.strengths.education },
    { key: "certifications", label: "Certifications", value: profileData.strengths.certifications },
  ];

  return <section className="dashboard-page"><WorkspaceSidebar active="/profile" navigate={navigate} onLogout={logout} /><main className="dashboard-main workspace-main">
    <button className="back-link" onClick={() => navigate("/dashboard")}><FaArrowLeft /> Back to dashboard</button>
    <div className="workspace-heading profile-heading"><div><span className="eyebrow">Your profile</span><h1>Make your next opportunity easier to find.</h1><p>Keep your professional snapshot current for better recommendations.</p></div><button className="dash-secondary-btn"><FaEdit /> Edit profile</button></div>
    <div className="profile-layout">
      <section
        className={`profile-card profile-identity ${isPhotoDropTarget ? "photo-drop-target" : ""}`}
        onDragOver={(event) => { event.preventDefault(); setIsPhotoDropTarget(true); }}
        onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setIsPhotoDropTarget(false); }}
        onDrop={handlePhotoDrop}
      >
        <div className="profile-avatar-wrap">
          {profileData.profileImage
            ? <img className="profile-avatar-image" src={profileData.profileImage} alt={`${profileData.fullName} profile`} />
            : <div className="avatar">{profileData.initials}</div>}
          <input
            ref={fileInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            hidden
            onChange={(event) => uploadProfilePhoto(event.target.files?.[0])}
          />
          <button className="profile-avatar-edit" type="button" aria-label="Upload profile photo" title="Upload profile photo" onClick={() => fileInputRef.current?.click()} disabled={uploadingPhoto}>
            <FaCamera />
          </button>
        </div>
        <small className="profile-photo-hint">Drop a photo here or use the camera button</small>
        {uploadingPhoto && <small>Uploading photo...</small>}
        {photoError && <small className="profile-photo-error" role="alert">{photoError}</small>}
        <h2>{profileData.fullName}</h2>
        <span className="profile-email"><FaEnvelope /> {profileData.email}</span>
        <p>{profileData.headline}</p>
        <span><FaMapMarkerAlt /> {profileData.location || "Location not found in CV"}</span>
        <div className="profile-completion">
          <div><strong>Top job match</strong><b>{profileData.hasBestJobMatch ? `${topJobMatch}%` : "—"}</b></div>
          <div className="progress-line" role="progressbar" aria-label="Top job match" aria-valuenow={profileData.hasBestJobMatch ? topJobMatch : 0} aria-valuemin="0" aria-valuemax="100">
            <div style={{ width: `${profileData.hasBestJobMatch ? topJobMatch : 0}%` }} />
          </div>
          <small>{profileData.bestJobTitle || "Upload your CV and find matches to see your best role."}</small>
          <div className="profile-match-strengths">
            <strong>{profileData.hasBestJobMatch ? "CV section strengths for this job" : "CV section coverage"}</strong>
            {strengthBars.map(({ key, label, value }) => (
              <div className="profile-strength-row" key={key}>
                <div><span>{label}</span><b>{value}%</b></div>
                <div className="profile-strength-track" role="progressbar" aria-label={`${label} ${profileData.hasBestJobMatch ? "job match strength" : "CV coverage"}`} aria-valuenow={value} aria-valuemin="0" aria-valuemax="100">
                  <div style={{ width: `${value}%` }} />
                </div>
              </div>
            ))}
            {!profileData.hasBestJobMatch && <small>Find job matches to compare each section against the first ranked role.</small>}
          </div>
        </div>
      </section>

      <section className="profile-card">
        <div className="card-title">
          <div><span className="eyebrow">Professional snapshot</span><h2>About you</h2></div>
          <FaCheck className="success-icon" />
        </div>

        <div className="profile-fields">
          <div><label>CV title</label><strong>{profileData.headline}</strong></div>
          <div><label>CGPA</label><strong>{profileData.cgpa || "Not found in CV"}</strong></div>
          <div><label>Top job match</label><strong>{profileData.hasBestJobMatch ? `${topJobMatch}%` : "No match yet"}</strong></div>
        </div>

        <div className="profile-section">
          <label>Summary</label>
          <p style={{ color: "#475569", lineHeight: 1.7 }}>{profileData.summary}</p>
        </div>

        <div className="profile-section">
          <label>Core skills</label>
          <div className="skill-tags">
            {profileData.skills.map((skill) => <span className="matched" key={skill}>{skill}</span>)}
            {!profileData.skills.length && <span>Not found in CV</span>}
          </div>
        </div>

        <div className="profile-section">
          <label>Contact details</label>
          <div className="profile-fields">
            <div><label><FaEnvelope /> Email</label><strong>{profileData.email}</strong></div>
            <div><label>Phone</label><strong>{profileData.phone || "Not found in CV"}</strong></div>
            <div><label><FaGithub /> GitHub</label><strong>{profileData.github || "Not found in CV"}</strong></div>
            <div><label><FaLinkedin /> LinkedIn</label><strong>{profileData.linkedin || "Not found in CV"}</strong></div>
          </div>
        </div>

        <div className="profile-section">
          <label>Education</label>
          <ul style={{ margin: "8px 0 0 18px", color: "#475569", lineHeight: 1.8 }}>
            {profileData.education.map((item) => <li key={item}>{item}</li>)}
            {!profileData.education.length && <li>Not found in CV</li>}
          </ul>
        </div>

        <div className="profile-section">
          <label>Experience</label>
          <ul style={{ margin: "8px 0 0 18px", color: "#475569", lineHeight: 1.8 }}>
            {profileData.experience.map((item) => <li key={item}>{item}</li>)}
            {!profileData.experience.length && <li>Not found in CV</li>}
          </ul>
        </div>

        <div className="profile-section">
          <label>Projects</label>
          <ul style={{ margin: "8px 0 0 18px", color: "#475569", lineHeight: 1.8 }}>
            {profileData.projects.map((project) => <li key={project}>{project}</li>)}
            {!profileData.projects.length && <li>Not found in CV</li>}
          </ul>
        </div>

        <div className="profile-section">
          <label>Research</label>
          <ul style={{ margin: "8px 0 0 18px", color: "#475569", lineHeight: 1.8 }}>
            {profileData.research.map((item) => <li key={item}>{item}</li>)}
            {!profileData.research.length && <li>Not found in CV</li>}
          </ul>
        </div>

        <div className="profile-section">
          <label>Certifications</label>
          <div className="skill-tags">
            {profileData.certifications.map((item) => <span className="matched" key={item}>{item}</span>)}
            {!profileData.certifications.length && <span>Not found in CV</span>}
          </div>
        </div>

        <div className="profile-section">
          <label>Languages</label>
          <div className="skill-tags">
            {profileData.languages.map((item) => <span className="matched" key={item}>{item}</span>)}
            {!profileData.languages.length && <span>Not found in CV</span>}
          </div>
        </div>
      </section>
    </div>
  </main></section>;
}

export default Profile;