const express = require('express');
const router = express.Router();
const axios = require('axios');
const fs = require('fs');
const FormData = require('form-data');
const cloudinary = require('cloudinary').v2;

const upload = require('../middleware/uploadMiddleware'); 
const profileImageUpload = upload.profileImageUpload;
const protect = require('../middleware/authMiddleware');
const Resume = require('../models/Resume'); 
const User = require('../models/User');

const FASTAPI_BASE_URL = process.env.FASTAPI_BASE_URL || 'http://127.0.0.1:8001';
const callFastAPI = async (path, data, config = {}) => {
    const normalizedPath = path.startsWith('/') ? path : `/${path}`;
    const url = `${FASTAPI_BASE_URL.replace(/\/$/, '')}${normalizedPath}`;
    return axios.post(url, data, {
        timeout: 30000,
        ...config,
    });
};

const parseUploadedResume = async (file) => {
    const formData = new FormData();
    formData.append('file', fs.createReadStream(file.path), {
        filename: file.originalname,
        contentType: file.mimetype,
    });

    return callFastAPI('/parse_resume', formData, {
        headers: { ...formData.getHeaders() },
    });
};

const buildCareerGuidancePayload = (resume, bestJob) => ({
    resume: resume || {},
    target_role: bestJob?.job_title || bestJob?.title || 'target role',
    job_description: bestJob?.job_description || bestJob?.description || '',
    job_requirements: Array.isArray(bestJob?.job_requirements)
        ? bestJob.job_requirements
        : (Array.isArray(bestJob?.required_skills) ? bestJob.required_skills : []),
    match_percentage: typeof bestJob?.match_percentage === 'number' ? bestJob.match_percentage : 0,
});

const handleProfileImageUpload = (req, res, next) => {
    profileImageUpload.single('image')(req, res, (error) => {
        if (error) {
            return res.status(400).json({ success: false, message: error.message });
        }
        next();
    });
};

router.get('/profile', protect, async (req, res) => {
    try {
        const resume = await Resume.findOne({ user: req.user._id })
            .sort({ createdAt: -1 })
            .select('name email phone location cv_title cgpa summary skills education experience projects research certifications languages github linkedin profile_score updatedAt')
            .lean();

        let recommendedJobs = [];
        if (resume) {
            try {
                const matchResponse = await callFastAPI('/match_jobs_engine', {
                    skills: resume.skills || [],
                    education: resume.education || [],
                    experience: resume.experience || [],
                    projects: resume.projects || [],
                    research: resume.research || [],
                    certifications: resume.certifications || [],
                    summary: resume.summary || '',
                });
                recommendedJobs = matchResponse.data.job_matching_engine_results || [];
            } catch (matchError) {
                console.error('Profile job matching failed:', matchError.message);
            }
        }

        return res.status(200).json({
            success: true,
            user: {
                name: req.user.name,
                email: req.user.email,
                profileImage: req.user.profileImage || '',
            },
            resume,
            recommended_jobs: recommendedJobs,
        });
    } catch (error) {
        console.error('Profile fetch failed:', error.message);
        return res.status(500).json({ success: false, message: 'Unable to load profile data.' });
    }
});

router.post('/profile-image', protect, handleProfileImageUpload, async (req, res) => {
    if (!req.file) {
        return res.status(400).json({ success: false, message: 'Choose a profile image to upload.' });
    }

    const { CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET } = process.env;
    if (!CLOUDINARY_CLOUD_NAME || !CLOUDINARY_API_KEY || !CLOUDINARY_API_SECRET) {
        return res.status(503).json({ success: false, message: 'Cloudinary is not configured on the server.' });
    }

    cloudinary.config({
        cloud_name: CLOUDINARY_CLOUD_NAME,
        api_key: CLOUDINARY_API_KEY,
        api_secret: CLOUDINARY_API_SECRET,
    });

    let uploadedImage;
    try {
        uploadedImage = await new Promise((resolve, reject) => {
            const stream = cloudinary.uploader.upload_stream(
                { folder: 'gigcraft/profile-images', resource_type: 'image' },
                (error, result) => error ? reject(error) : resolve(result)
            );
            stream.end(req.file.buffer);
        });
        if (!uploadedImage?.secure_url || !uploadedImage?.public_id) {
            throw new Error('Cloudinary returned no image URL.');
        }
    } catch (error) {
        const status = Number(error.http_code || error.statusCode || 0);
        let message = 'Cloudinary upload failed. Check the server log and try again.';
        if (status === 401 || status === 403) {
            message = 'Cloudinary rejected the configured credentials. Verify the Cloudinary account settings.';
        } else if (status === 400) {
            message = 'Cloudinary rejected this image. Try another JPG, PNG, or WebP image under 5 MB.';
        } else if (status === 429) {
            message = 'Cloudinary rate limit reached. Try again later.';
        }
        console.error(`Profile image Cloudinary upload failed${status ? ` (HTTP ${status})` : ''}:`, error.message);
        return res.status(status === 400 ? 400 : 502).json({ success: false, message });
    }

    try {
        const user = await User.findById(req.user._id);
        if (!user) {
            await cloudinary.uploader.destroy(uploadedImage.public_id).catch(() => {});
            return res.status(404).json({ success: false, message: 'User not found.' });
        }

        const previousPublicId = user.profileImagePublicId;
        user.profileImage = uploadedImage.secure_url;
        user.profileImagePublicId = uploadedImage.public_id;
        await user.save();

        if (previousPublicId && previousPublicId !== uploadedImage.public_id) {
            cloudinary.uploader.destroy(previousPublicId).catch((error) => {
                console.error('Previous profile image cleanup failed:', error.message);
            });
        }

        return res.status(200).json({ success: true, profileImage: user.profileImage });
    } catch (error) {
        await cloudinary.uploader.destroy(uploadedImage.public_id).catch(() => {});
        console.error('Profile image database update failed:', error.message);
        return res.status(500).json({ success: false, message: 'Cloudinary stored the image, but your profile could not save its URL.' });
    }
});

// --- FIXED: PIPELINE RECOMMENDATION LOGIC ---
router.post('/jobs/recommend', protect, async (req, res) => {
    try {
        const targetUserId = req.user._id;
        
        const resumeDoc = await Resume.findOne({ user: targetUserId }).sort({ createdAt: -1 });
        
        if (!resumeDoc) {
            return res.status(200).json({ resume: null, recommended_jobs: [] });
        }

        try {
            const parsedSkills = Array.isArray(resumeDoc.skills) 
                ? resumeDoc.skills.map(s => typeof s === 'object' ? (s.name || '') : String(s))
                : [];

            // CHANGED: Added payload mapping for summary to pass structural components down to FastAPI
            const matchResponse = await callFastAPI('/match_jobs_engine', {
                skills: parsedSkills,
                education: resumeDoc.education || [],
                experience: resumeDoc.experience || [],
                projects: resumeDoc.projects || [],
                research: resumeDoc.research || [],
                certifications: resumeDoc.certifications || [],
                summary: resumeDoc.summary || ""
            });
            
            const engineJobs = matchResponse.data.job_matching_engine_results || [];
            let guidance = null;
            const bestJob = Array.isArray(engineJobs) && engineJobs.length > 0 ? engineJobs.reduce((best, current) => {
                const currentScore = Number(current?.match_percentage ?? 0);
                const bestScore = Number(best?.match_percentage ?? 0);
                return currentScore > bestScore ? current : best;
            }, engineJobs[0]) : null;
            const scoreValue = Number(bestJob?.match_percentage ?? resumeDoc.profile_score ?? 0);
            if (bestJob && Number(bestJob.match_percentage ?? 0) < 50) {
                try {
                    const guidanceResponse = await callFastAPI('/career_guidance', buildCareerGuidancePayload(resumeDoc, bestJob));
                    guidance = guidanceResponse.data;
                } catch (guidanceErr) {
                    console.error('Career guidance generation failed:', guidanceErr.message);
                }
            }

            const resumeWithScore = {
                ...(resumeDoc.toObject ? resumeDoc.toObject() : resumeDoc),
                profile_score: Number(guidance?.fit_score ?? scoreValue ?? 0),
            };

            return res.status(200).json({
                resume: resumeWithScore,
                recommended_jobs: engineJobs,
                career_guidance: guidance,
            });
        } catch (matchError) {
            console.error('FastAPI Engine connection failed:', matchError.message);
            return res.status(200).json({
                resume: resumeDoc,
                recommended_jobs: []
            });
        }
    } catch (err) {
        return res.status(500).json({ message: 'Internal server error', error: err.message });
    }
});

router.post('/upload', upload.single('resume'), async (req, res) => {
    try {
        if (!req.file) {
            return res.status(400).json({ message: 'No file uploaded' });
        }

        try {
            const parsedResponse = await parseUploadedResume(req.file);
            if (parsedResponse.data?.status === 'error' || parsedResponse.data?.is_cv === false) {
                if (fs.existsSync(req.file.path)) fs.unlinkSync(req.file.path);
                return res.status(422).json({
                    success: false,
                    message: parsedResponse.data?.message || 'This does not appear to be a CV or resume.',
                });
            }
        } catch (error) {
            if (fs.existsSync(req.file.path)) fs.unlinkSync(req.file.path);
            return res.status(500).json({
                success: false,
                message: 'Could not validate this document as a CV. FastAPI parsing service may be offline.',
            });
        }

        const targetUserId = req.user?._id || req.user?.id || req.body.userId || "6543210fedcba9876543210f";

        const newResume = new Resume({
            user: targetUserId,
            originalName: req.file.originalname,
            fileName: req.file.filename,
            filePath: req.file.path || `uploads/${req.file.filename}`,
            fileSize: req.file.size,
            fileType: req.file.mimetype,
            status: 'uploaded',
            skills: [],
            education: [],
            experience: [],
            projects: [],
            certifications: [],
            languages: []
        });

        await newResume.save();
        return res.status(200).json({ message: 'Resume uploaded successfully!', skills: [] });
    } catch (error) {
        return res.status(500).json({ message: 'Upload failed', error: error.message });
    }
});

// --- FIXED: EXTRACT PIPELINE LOGIC LOOP ---
router.post('/extract', upload.single('resume'), async (req, res) => {
    try {
        if (!req.file) {
            return res.status(400).json({ message: 'No file uploaded' });
        }

        const filePath = req.file.path;
        const formData = new FormData();
        formData.append('file', fs.createReadStream(filePath));

        let fastApiResponse;
        try {
            fastApiResponse = await callFastAPI('/parse_resume', formData, {
                headers: { ...formData.getHeaders() },
            });
        } catch (apiErr) {
            console.error("FastAPI parser down:", apiErr.message);
            if (fs.existsSync(filePath)) fs.unlinkSync(filePath);
            return res.status(500).json({ message: "FastAPI parsing service is offline." });
        }

        if (fs.existsSync(filePath)) {
            fs.unlinkSync(filePath);
        }

        const data = fastApiResponse.data;
        if (data?.status === 'error' || data?.is_cv === false) {
            return res.status(422).json({
                success: false,
                message: data?.message || 'This does not appear to be a CV or resume.',
            });
        }
        const targetUserId = req.user?._id || req.user?.id || req.body.userId || "6543210fedcba9876543210f";

        const scoreFromBestJob = (() => {
            const numeric = Number(Array.isArray(data?.recommended_jobs) && data.recommended_jobs.length ? data.recommended_jobs.reduce((best, current) => {
                const currentScore = Number(current?.match_percentage ?? 0);
                const bestScore = Number(best?.match_percentage ?? 0);
                return currentScore > bestScore ? current : best;
            }, data.recommended_jobs[0])?.match_percentage ?? 0 : 0);
            return Number.isFinite(numeric) ? numeric : 0;
        })();

        const profileScore = Number(data?.profile_score ?? scoreFromBestJob ?? 0);

        const updatedFields = {
            status: 'completed',
            name: data.name || "",
            location: data.location || "",
            email: data.email || "",
            github: data.github || "",
            linkedin: data.linkedin || "",
            phone: data.phone || "",
            summary: data.summary || "",
            cv_title: data.cv_title || "",
            cgpa: data.cgpa || "",
            profile_score: profileScore,
            skills: data.skills || [],
            education: data.education || [],
            experience: data.experience || [],
            projects: data.projects || [],
            research: data.research || [],
            certifications: data.certificates || data.certifications || [],
            languages: data.languages || []
        };

        let updatedDoc = await Resume.findOneAndUpdate(
            { user: targetUserId },
            { $set: updatedFields },
            { returnDocument: 'after', sort: { createdAt: -1 } }
        );

        if (!updatedDoc) {
            updatedDoc = await Resume.create({
                user: targetUserId,
                originalName: req.file.originalname,
                fileName: req.file.filename,
                filePath: req.file.path,
                fileSize: req.file.size,
                fileType: req.file.mimetype,
                ...updatedFields
            });
        }

        // --- DYNAMIC PIPELINE FIX HERE ---
        // Instead of returning an empty array right after parsing, we trigger 
        // the matching engine immediately so the initial upload returns jobs!
        let automaticJobsList = [];
        let careerGuidance = null;
        let profileScoreFromJobs = profileScore;
        try {
            const engineResponse = await callFastAPI('/match_jobs_engine', {
                skills: updatedFields.skills,
                education: updatedFields.education,
                experience: updatedFields.experience,
                projects: updatedFields.projects,
                research: updatedFields.research,
                certifications: updatedFields.certifications,
                summary: updatedFields.summary
            });
            automaticJobsList = engineResponse.data.job_matching_engine_results || [];
            const bestJob = automaticJobsList.length > 0 ? automaticJobsList.reduce((best, current) => {
                const currentScore = Number(current?.match_percentage ?? 0);
                const bestScore = Number(best?.match_percentage ?? 0);
                return currentScore > bestScore ? current : best;
            }, automaticJobsList[0]) : null;

            if (bestJob) {
                profileScoreFromJobs = Number(bestJob.match_percentage ?? profileScoreFromJobs ?? 0);
            }

            if (bestJob && Number(bestJob.match_percentage ?? 0) < 50) {
                try {
                    const guidanceResponse = await callFastAPI('/career_guidance', buildCareerGuidancePayload(updatedFields, bestJob));
                    careerGuidance = guidanceResponse.data;
                    if (guidanceResponse.data?.fit_score != null) {
                        profileScoreFromJobs = Number(guidanceResponse.data.fit_score);
                    }
                } catch (guidanceErr) {
                    console.error('Career guidance generation failed:', guidanceErr.message);
                }
            }
        } catch (engineErr) {
            console.error("Automatic recommendation matching downstream failed:", engineErr.message);
        }

        const finalizedResume = {
            ...(updatedDoc && updatedDoc.toObject ? updatedDoc.toObject() : updatedDoc),
            ...updatedFields,
            profile_score: profileScoreFromJobs,
        };

        await Resume.findOneAndUpdate(
            { user: targetUserId },
            { $set: { profile_score: profileScoreFromJobs } },
            { sort: { createdAt: -1 } }
        );

        return res.status(200).json({
            resume: finalizedResume,
            recommended_jobs: automaticJobsList,
            career_guidance: careerGuidance,
        });

    } catch (error) {
        console.error('AI parsing failed:', error.message);
        return res.status(500).json({ message: 'Extraction failed', error: error.message });
    }
});

router.post('/gig/generate', async (req, res) => {
    try {
        const gigResponse = await callFastAPI('/generate_gig', req.body, {
            headers: { 'Content-Type': 'application/json' },
        });
        return res.status(200).json(gigResponse.data);
    } catch (error) {
        const details = error.response?.data?.detail
            || error.response?.data?.error
            || error.message;
        const message = typeof details === 'string'
            ? details
            : 'Gemini gig generation failed. Check the AI service logs and try again.';
        console.error('Gig generation failed:', message);
        return res.status(error.response?.status || 502).json({ message });
    }
});

router.post('/career-guidance', async (req, res) => {
    try {
        const guidanceResponse = await callFastAPI('/career_guidance', req.body, {
            headers: { 'Content-Type': 'application/json' },
        });
        return res.status(200).json(guidanceResponse.data);
    } catch (error) {
        console.error('Career guidance service failed:', error.message);
        return res.status(502).json({
            message: 'Career guidance service is offline.',
            details: error.response?.data || error.message,
        });
    }
});

module.exports = router;