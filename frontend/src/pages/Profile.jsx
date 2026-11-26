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

const getProfileSnapshot = (serverData = null) => {
  try {
    const cachedResume = JSON.parse(localStorage.getItem("gigcraft_extracted_resume") || "null");
    const serverResume = serverData?.resume || {};
    const resume = serverData?.resume || cachedResume || {};
    const authUser = JSON.parse(localStorage.getItem("authUser") || "null") || {};
    const user = serverData?.user || authUser;
    const guidance = JSON.parse(localStorage.getItem("gigcraft_guidance") || "null");

    const skills = normalizeList(resume?.skills || []);
    const education = normalizeList(resume?.education || []);
    const experience = normalizeList(resume?.experience || []);
    const projects = normalizeList(resume?.projects || []);
    const summary = resume?.summary || "Your profile summary will appear here after you upload a CV.";
    const headline = extractCvTitle({ ...cachedResume, ...resume, cv_title: resume?.cv_title || cachedResume?.cv_title }, experience);
    const location = resume?.location || resume?.city || resume?.country || "";
    const email = user?.email || resume?.email || resume?.contact?.email || "Email not found";
    const github = resume?.github || resume?.links?.github || "";
    const linkedin = resume?.linkedin || resume?.links?.linkedin || "";
    const profileScore = Number(guidance?.fit_score ?? resume?.profile_score ?? 0);
    const initials = (resume?.name && resume.name !== "Your Name" ? resume.name : user?.name || "Profile")
      .split(" ").slice(0, 2).map((part) => part[0]).join("").toUpperCase() || "P";

    return {
      fullName: resume?.name && resume.name !== "Your Name" ? resume.name : (user?.name || "Your Name"),
      profileImage: user?.profileImage || "",
      headline,
      location,
      email,
      github,
      linkedin,
      summary,
      cgpa: extractCgpa({ cgpa: serverResume.cgpa || cachedResume?.cgpa }, education),
      skills,
      education,
      experience,
      projects,
      profileScore: Math.max(0, Math.min(100, profileScore)),
      initials,
    };
  } catch {
    return {
      fullName: "Your Name",
      headline: "Career-focused professional",
      location: "Pakistan",
      email: "your.email@example.com",
      github: "https://github.com/your-profile",
      linkedin: "https://linkedin.com/in/your-profile",
      summary: "Your profile summary will appear here after you upload a CV.",
      profileImage: "",
      cgpa: "",
      skills: [],
      education: [],
      experience: [],
      projects: [],
      profileScore: 35,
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
        if (active) setProfileData(getProfileSnapshot(data));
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

  const profileStrength = Math.max(10, Math.min(100, profileData.profileScore));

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
          <div><strong>Profile strength</strong><b>{Math.round(profileStrength)}%</b></div>
          <div className="progress-line"><div style={{ width: `${profileStrength}%` }} /></div>
          <small>Updated from your latest uploaded CV.</small>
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
          <div><label>Education</label><strong>{profileData.education[0] || "Not found in CV"}</strong></div>
          <div><label>Experience</label><strong>{profileData.experience[0] || "Not found in CV"}</strong></div>
          <div><label>Profile score</label><strong>{Math.round(profileStrength)}%</strong></div>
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
            <div><label><FaGithub /> GitHub</label><strong>{profileData.github || "Not found in CV"}</strong></div>
            <div><label><FaLinkedin /> LinkedIn</label><strong>{profileData.linkedin || "Not found in CV"}</strong></div>
          </div>
        </div>

        <div className="profile-section">
          <label>Projects</label>
          <ul style={{ margin: "8px 0 0 18px", color: "#475569", lineHeight: 1.8 }}>
            {profileData.projects.map((project) => <li key={project}>{project}</li>)}
            {!profileData.projects.length && <li>Not found in CV</li>}
          </ul>
        </div>
      </section>
    </div>
  </main></section>;
}

export default Profile;