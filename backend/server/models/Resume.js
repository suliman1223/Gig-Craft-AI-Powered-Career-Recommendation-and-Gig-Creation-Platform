const mongoose = require("mongoose");

const ResumeSchema = new mongoose.Schema(
  {
   
    user: {
      type: mongoose.Schema.Types.ObjectId,
      ref: "User",
      required: true,
    },

    
    originalName: {
      type: String,
      required: true,
    },

    fileName: {
      type: String,
      required: true,
    },

    filePath: {
      type: String,
      required: true,
    },

    fileSize: {
      type: Number,
      required: true,
    },

    fileType: {
      type: String,
      required: true,
    },

    // Resume Processing Status
    status: {
      type: String,
      enum: ["uploaded", "processing", "completed", "failed"],
      default: "uploaded",
    },

    // AI Extracted Data (will be filled later)
    name: {
      type: String,
      default: "",
    },

    location: {
      type: String,
      default: "",
    },

    email: {
      type: String,
      default: "",
    },

    github: {
      type: String,
      default: "",
    },

    linkedin: {
      type: String,
      default: "",
    },

    phone: {
      type: String,
      default: "",
    },

    summary: {
      type: String,
      default: "",
    },

    cv_title: {
      type: String,
      default: "",
    },

    cgpa: {
      type: String,
      default: "",
    },

    profile_score: {
      type: Number,
      default: 0,
    },

    skills: {
      type: [String],
      default: [],
    },

    education: {
      type: Array,
      default: [],
    },

    experience: {
      type: Array,
      default: [],
    },

    projects: {
      type: Array,
      default: [],
    },

    research: {
      type: Array,
      default: [],
    },

    certifications: {
      type: Array,
      default: [],
    },

    languages: {
      type: [String],
      default: [],
    },
  },
  {
    timestamps: true,
  }
);
const Resume = mongoose.model("Resume", ResumeSchema);

module.exports = Resume;