document.addEventListener('DOMContentLoaded', () => {
    // State
    let currentInputTab = 'urls'; // 'urls' or 'search'
    let currentJobId = null;
    let pollInterval = null;
    let extractedVideos = [];

    // DOM Elements
    const tabUrls = document.getElementById('tab-urls');
    const tabSearch = document.getElementById('tab-search');
    const groupUrls = document.getElementById('group-urls');
    const groupSearch = document.getElementById('group-search');
    const urlsInput = document.getElementById('urls-input');
    const searchInput = document.getElementById('search-input');
    const maxResultsInput = document.getElementById('max-results-input');
    const maxResultsVal = document.getElementById('max-results-val');
    
    const modeSelect = document.getElementById('mode-select');
    const apiKeyInput = document.getElementById('api-key-input');
    const toggleApiKey = document.getElementById('toggle-api-key');
    const apiGroup = document.getElementById('api-key-group');
    
    const extractorForm = document.getElementById('extractor-form');
    const btnExtract = document.getElementById('btn-extract');
    const btnText = btnExtract.querySelector('.btn-text');
    const btnLoader = btnExtract.querySelector('.btn-loader');
    
    const statusCard = document.getElementById('status-card');
    const jobStatusBadge = document.getElementById('job-status-badge');
    const progressFill = document.getElementById('progress-fill');
    const progressText = document.getElementById('progress-text');
    const progressPercent = document.getElementById('progress-percent');
    
    const emptyState = document.getElementById('empty-state');
    const resultsContainer = document.getElementById('results-container');
    const extractedCount = document.getElementById('extracted-count');
    const videoGrid = document.getElementById('video-grid');
    
    const videoModal = document.getElementById('video-modal');
    const modalClose = document.getElementById('modal-close');
    const modalBackdrop = document.getElementById('modal-backdrop');
    const modalBody = document.getElementById('modal-body');

    // Check FFmpeg status on load
    async function checkFFmpeg() {
        try {
            const response = await fetch('/api/ffmpeg/check');
            if (response.ok) {
                const data = await response.json();
                const warningBanner = document.getElementById('ffmpeg-warning');
                if (warningBanner) {
                    if (data.installed) {
                        warningBanner.classList.add('hidden');
                    } else {
                        warningBanner.classList.remove('hidden');
                    }
                }
            }
        } catch (error) {
            console.error('Error checking FFmpeg status:', error);
        }
    }
    checkFFmpeg();

    // Setup tabs
    tabUrls.addEventListener('click', () => switchTab('urls'));
    tabSearch.addEventListener('click', () => switchTab('search'));

    function switchTab(tab) {
        currentInputTab = tab;
        if (tab === 'urls') {
            tabUrls.classList.add('active');
            tabSearch.classList.remove('active');
            groupUrls.classList.remove('hidden');
            groupSearch.classList.add('hidden');
            urlsInput.required = true;
            searchInput.required = false;
        } else {
            tabUrls.classList.remove('active');
            tabSearch.classList.add('active');
            groupUrls.classList.add('hidden');
            groupSearch.classList.remove('hidden');
            urlsInput.required = false;
            searchInput.required = true;
        }
    }

    // Initialize required field
    switchTab('urls');

    // Max results slider update
    maxResultsInput.addEventListener('input', (e) => {
        maxResultsVal.textContent = e.target.value;
    });

    // Toggle password visibility
    toggleApiKey.addEventListener('click', () => {
        const type = apiKeyInput.type === 'password' ? 'text' : 'password';
        apiKeyInput.type = type;
        
        // Update SVG icon
        if (type === 'text') {
            toggleApiKey.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path><line x1="1" y1="1" x2="23" y2="23"></line></svg>`;
        } else {
            toggleApiKey.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>`;
        }
    });

    // Handle extraction method changes to intelligently show/hide/require API key input
    modeSelect.addEventListener('change', () => {
        if (modeSelect.value === 'api') {
            apiKeyInput.placeholder = "Enter API Key (Required for API mode)";
        } else {
            apiKeyInput.placeholder = "Enter API Key to use official API";
        }
    });

    // Form Submission
    extractorForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        // Reset state
        if (pollInterval) clearInterval(pollInterval);
        emptyState.classList.remove('hidden');
        resultsContainer.classList.add('hidden');
        statusCard.classList.add('hidden');
        videoGrid.innerHTML = '';
        
        // Parse inputs
        const mode = modeSelect.value;
        const apiKey = apiKeyInput.value.trim();
        const urls = currentInputTab === 'urls' 
            ? urlsInput.value.split('\n').map(u => u.trim()).filter(u => u.length > 0)
            : [];
        const search = currentInputTab === 'search' ? searchInput.value.trim() : '';
        const maxResults = parseInt(maxResultsInput.value);

        if (mode === 'api' && !apiKey) {
            alert('YouTube Data API mode requires a valid API key.');
            return;
        }

        // Show loading state
        btnExtract.disabled = true;
        btnText.textContent = "Starting extraction...";
        btnLoader.classList.remove('hidden');

        try {
            const response = await fetch('/api/extract', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    urls,
                    search,
                    mode,
                    api_key: apiKey,
                    max_results: maxResults
                })
            });

            const data = await response.json();
            
            if (!response.ok) {
                throw new Error(data.error || 'Failed to start extraction.');
            }

            currentJobId = data.job_id;
            
            // Show status UI
            statusCard.classList.remove('hidden');
            updateJobStatusUI({
                status: 'queued',
                progress: { current: 0, total: urls.length || maxResults, message: 'Queued...' }
            });

            // Start Polling
            pollInterval = setInterval(pollJobStatus, 1500);

        } catch (error) {
            alert(error.message);
            resetExtractButton();
        }
    });

    async function pollJobStatus() {
        if (!currentJobId) return;
        
        try {
            const response = await fetch(`/api/status/${currentJobId}`);
            if (!response.ok) {
                throw new Error('Failed to fetch job status.');
            }
            
            const jobData = await response.json();
            updateJobStatusUI(jobData);
            
            if (jobData.status === 'completed') {
                clearInterval(pollInterval);
                resetExtractButton();
                displayResults(jobData.results);
            } else if (jobData.status === 'failed') {
                clearInterval(pollInterval);
                resetExtractButton();
                alert(`Extraction failed: ${jobData.error_message}`);
            }
        } catch (error) {
            console.error('Polling error:', error);
        }
    }

    function updateJobStatusUI(job) {
        jobStatusBadge.textContent = job.status;
        
        // Remove old classes
        jobStatusBadge.className = 'status-badge';
        if (job.status === 'running') jobStatusBadge.classList.add('badge-running');
        if (job.status === 'completed') jobStatusBadge.classList.add('badge-completed');
        if (job.status === 'failed') jobStatusBadge.classList.add('badge-failed');

        const current = job.progress.current || 0;
        const total = job.progress.total || 0;
        const message = job.progress.message || '';
        
        progressText.textContent = message;
        
        let percent = 0;
        if (total > 0) {
            percent = Math.round((current / total) * 100);
        } else if (job.status === 'completed') {
            percent = 100;
        }
        
        progressFill.style.width = `${percent}%`;
        progressPercent.textContent = `${percent}%`;
    }

    function resetExtractButton() {
        btnExtract.disabled = false;
        btnText.textContent = "Extract Metadata";
        btnLoader.classList.add('hidden');
    }

    function formatNumber(num) {
        if (num === null || num === undefined) return 'N/A';
        if (num >= 1000000) {
            return (num / 1000000).toFixed(1) + 'M';
        }
        if (num >= 1000) {
            return (num / 1000).toFixed(1) + 'K';
        }
        return num.toLocaleString();
    }

    function createProgressCardHtml(jobId, mediaType, quality) {
        const typeLabel = mediaType.toUpperCase();
        const qualityLabel = quality === 'best' ? 'Best Quality' : quality;
        return `
            <div class="download-progress-card" data-job-id="${jobId}">
                <div class="progress-header">
                    <span class="progress-status-text">Preparing ${typeLabel} (${qualityLabel})...</span>
                    <span class="progress-percent-val">0%</span>
                </div>
                <div class="progress-bar-wrapper">
                    <div class="progress-bar-fill" style="width: 0%;"></div>
                </div>
                <div class="progress-stats">
                    <span class="progress-stat-item speed">
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2v20M17 5l-5-5-5 5"/></svg>
                        <span class="val">--</span>
                    </span>
                    <span class="progress-stat-item size">
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/></svg>
                        <span class="val">--</span>
                    </span>
                    <span class="progress-stat-item eta">
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
                        <span class="val">--</span>
                    </span>
                </div>
                <button class="btn btn-cancel-mini" data-job-id="${jobId}">
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
                    Cancel Download
                </button>
            </div>
        `;
    }

    // Handle video/audio download triggers with Cancel support
    async function triggerMediaDownload(videoId, mediaType, quality, buttonEl, videoUrl) {
        const labelSpan = buttonEl.querySelector('span:last-of-type');
        const originalText = labelSpan.textContent;
        let isHovered = false;
        const typeLabel = mediaType.toUpperCase();
        
        // Check if button is already downloading -> cancel trigger!
        if (buttonEl.classList.contains('downloading')) {
            const activeJobId = buttonEl.getAttribute('data-job-id');
            if (activeJobId) {
                labelSpan.textContent = "Cancelling...";
                try {
                    await fetch(`/api/download_media/cancel/${activeJobId}`, { method: 'POST' });
                } catch (err) {
                    console.error("Error sending cancel request:", err);
                }
            }
            return;
        }
        
        // Find progress container
        let progressContainer;
        if (buttonEl.classList.contains('btn-modal-mp4') || buttonEl.classList.contains('btn-modal-mp3')) {
            progressContainer = document.querySelector('.modal-progress-container');
        } else {
            const parentCard = buttonEl.closest('.video-card');
            if (parentCard) {
                progressContainer = parentCard.querySelector(`.card-progress-container-${videoId}`);
            }
        }
        
        // Activate download state
        buttonEl.classList.add('downloading');
        labelSpan.textContent = "Queued...";
        
        // Setup Hover Handlers
        buttonEl.onmouseenter = () => {
            isHovered = true;
            if (buttonEl.classList.contains('downloading')) {
                labelSpan.textContent = "Cancel?";
                buttonEl.classList.add('btn-cancel-hover');
            }
        };
        
        buttonEl.onmouseleave = () => {
            isHovered = false;
            buttonEl.classList.remove('btn-cancel-hover');
        };
        
        try {
            // 1. Submit download request to server
            const startResponse = await fetch('/api/download_media/start', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    video_id: videoId,
                    media_type: mediaType,
                    quality: quality,
                    url: videoUrl
                })
            });
            
            const startData = await startResponse.json();
            if (!startResponse.ok) {
                throw new Error(startData.error || 'Failed to start download job.');
            }
            
            const jobId = startData.download_job_id;
            buttonEl.setAttribute('data-job-id', jobId);
            
            // If cached, trigger download instantly
            if (startData.cached) {
                labelSpan.textContent = "Ready!";
                window.location.href = `/api/download_media/file/${jobId}`;
                resetButtonState();
                return;
            }

            // Initialize Progress Card
            if (progressContainer) {
                progressContainer.classList.remove('hidden');
                progressContainer.innerHTML = createProgressCardHtml(jobId, mediaType, quality);
                
                // Add cancellation click listener to mini cancel button
                const cancelBtn = progressContainer.querySelector('.btn-cancel-mini');
                if (cancelBtn) {
                    cancelBtn.onclick = async (e) => {
                        e.stopPropagation();
                        cancelBtn.innerHTML = `Cancelling...`;
                        cancelBtn.disabled = true;
                        try {
                            await fetch(`/api/download_media/cancel/${jobId}`, { method: 'POST' });
                        } catch (err) {
                            console.error("Error sending cancel request:", err);
                        }
                    };
                }
            }
            
            // 2. Poll job status until complete
            const pollInterval = setInterval(async () => {
                try {
                    const statusResponse = await fetch(`/api/download_media/status/${jobId}`);
                    if (!statusResponse.ok) {
                        clearInterval(pollInterval);
                        throw new Error('Failed to fetch download status.');
                    }
                    
                    const job = await statusResponse.json();
                    const percent = job.progress || "0%";
                    const percentInt = parseInt(percent.replace('%', '')) || 0;
                    const speed = job.speed || "--";
                    const size = job.size || "--";
                    const eta = job.eta || "--";
                    const message = job.message || "Downloading...";

                    // Update UI elements in progress container
                    if (progressContainer) {
                        const statusEl = progressContainer.querySelector('.progress-status-text');
                        const percentEl = progressContainer.querySelector('.progress-percent-val');
                        const fillEl = progressContainer.querySelector('.progress-bar-fill');
                        const speedEl = progressContainer.querySelector('.progress-stat-item.speed .val');
                        const sizeEl = progressContainer.querySelector('.progress-stat-item.size .val');
                        const etaEl = progressContainer.querySelector('.progress-stat-item.eta .val');
                        
                        if (statusEl) {
                            if (job.status === 'downloading') {
                                statusEl.textContent = `Downloading ${typeLabel}...`;
                            } else if (job.status === 'merging') {
                                statusEl.textContent = "Merging streams using FFmpeg...";
                            } else if (job.status === 'completed') {
                                statusEl.textContent = "Finished! Saving...";
                            } else if (job.status === 'cancelled') {
                                statusEl.textContent = "Cancelled by user.";
                            } else {
                                statusEl.textContent = message;
                            }
                        }
                        if (percentEl) percentEl.textContent = percent;
                        if (fillEl) fillEl.style.width = `${percentInt}%`;
                        if (speedEl) speedEl.textContent = speed;
                        if (sizeEl) sizeEl.textContent = size;
                        if (etaEl) etaEl.textContent = eta;
                    }
                    
                    if (job.status === 'downloading') {
                        if (!isHovered) {
                            labelSpan.textContent = `Down: ${job.progress}`;
                        }
                    } else if (job.status === 'merging') {
                        if (!isHovered) {
                            labelSpan.textContent = "Merging...";
                        }
                    } else if (job.status === 'completed') {
                        clearInterval(pollInterval);
                        labelSpan.textContent = "Saving...";
                        
                        if (progressContainer) {
                            setTimeout(() => {
                                progressContainer.classList.add('hidden');
                                progressContainer.innerHTML = '';
                            }, 2000);
                        }
                        
                        // Trigger browser attachment download
                        window.location.href = `/api/download_media/file/${jobId}`;
                        
                        setTimeout(resetButtonState, 1000);
                    } else if (job.status === 'cancelled') {
                        clearInterval(pollInterval);
                        labelSpan.textContent = "Cancelled";
                        
                        if (progressContainer) {
                            setTimeout(() => {
                                progressContainer.classList.add('hidden');
                                progressContainer.innerHTML = '';
                            }, 1500);
                        }
                        
                        buttonEl.classList.remove('btn-cancel-hover');
                        setTimeout(resetButtonState, 1200);
                    } else if (job.status === 'failed') {
                        clearInterval(pollInterval);
                        
                        if (progressContainer) {
                            setTimeout(() => {
                                progressContainer.classList.add('hidden');
                                progressContainer.innerHTML = '';
                            }, 4000);
                        }
                        
                        throw new Error(job.message || 'Download task failed.');
                    }
                    
                } catch (err) {
                    clearInterval(pollInterval);
                    alert(err.message);
                    resetButtonState();
                }
            }, 800);
            
        } catch (error) {
            alert(`Error initiating download: ${error.message}`);
            resetButtonState();
        }
        
        function resetButtonState() {
            buttonEl.classList.remove('downloading');
            buttonEl.classList.remove('btn-cancel-hover');
            buttonEl.removeAttribute('data-job-id');
            buttonEl.onmouseenter = null;
            buttonEl.onmouseleave = null;
            labelSpan.textContent = originalText;
        }
    }

    function displayResults(videos) {
        extractedVideos = videos;
        emptyState.classList.add('hidden');
        resultsContainer.classList.remove('hidden');
        
        extractedCount.textContent = `${videos.length} Video${videos.length !== 1 ? 's' : ''}`;
        videoGrid.innerHTML = '';
        
        videos.forEach((video, index) => {
            // Build resolution options dynamically
            let resolutionOptionsHtml = '<option value="best">Best</option>';
            if (video.available_resolutions && video.available_resolutions.length > 0) {
                video.available_resolutions.forEach(res => {
                    resolutionOptionsHtml += `<option value="${res}">${res}</option>`;
                });
            } else {
                // Fallback standard options
                resolutionOptionsHtml += `
                    <option value="1080p">1080p</option>
                    <option value="720p">720p</option>
                    <option value="360p">360p</option>
                `;
            }

            const card = document.createElement('div');
            card.className = 'video-card glass-card';
            card.innerHTML = `
                <div class="card-thumbnail-wrapper">
                    <img class="card-thumbnail" src="${video.thumbnail_url || 'https://via.placeholder.com/320x180?text=No+Thumbnail'}" alt="${video.title}">
                    <span class="duration-badge">${video.duration}</span>
                </div>
                <div class="card-content">
                    <h4 class="card-title" title="${video.title}">${video.title}</h4>
                    <div class="card-channel">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M22.54 6.42a2.78 2.78 0 0 0-1.95-1.96C18.88 4 12 4 12 4s-6.88 0-8.59.46a2.78 2.78 0 0 0-1.95 1.96A29 29 0 0 0 1 11.75a29 29 0 0 0 .46 5.33A2.78 2.78 0 0 0 3.4 19c1.72.46 8.6.46 8.6.46s6.88 0 8.59-.46a2.78 2.78 0 0 0 1.95-1.96 29 29 0 0 0 .46-5.33 29 29 0 0 0-.46-5.33z"></path></svg>
                        <span>${video.channel_title}</span>
                    </div>
                    <div class="card-stats">
                        <div class="stat-item" title="Views">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>
                            <span>${formatNumber(video.view_count)}</span>
                        </div>
                        <div class="stat-item" title="Likes">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"></path></svg>
                            <span>${formatNumber(video.like_count)}</span>
                        </div>
                    </div>
                    
                    <!-- Media Download Controls with Quality Selector -->
                    <div class="card-actions" onclick="event.stopPropagation()">
                        <div class="download-control">
                            <select class="quality-select media-quality video-quality-${video.video_id}">
                                ${resolutionOptionsHtml}
                            </select>
                            <button class="btn-media-download btn-mp4" data-id="${video.video_id}">
                                <span class="btn-spinner">⌛</span>
                                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"></path></svg>
                                <span>Video</span>
                            </button>
                        </div>
                        <div class="download-control">
                            <select class="quality-select media-quality audio-quality-${video.video_id}">
                                <option value="best">Best</option>
                                <option value="128k">128k</option>
                                <option value="64k">64k</option>
                            </select>
                            <button class="btn-media-download btn-mp3" data-id="${video.video_id}">
                                <span class="btn-spinner">⌛</span>
                                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M9 18V5l12-2v13M6 18c0-1.7 1.3-3 3-3s3 1.3 3 3-1.3 3-3 3-3-1.3-3-3zm12-2c0-1.7 1.3-3 3-3s3 1.3 3 3-1.3 3-3 3-3-1.3-3-3z"></path></svg>
                                <span>Audio</span>
                            </button>
                        </div>
                    </div>
                    <!-- Progress Card Container -->
                    <div class="card-progress-container-${video.video_id} hidden" onclick="event.stopPropagation()">
                    </div>
                </div>
            `;
            
            // Add click listeners to download buttons
            const mp4Btn = card.querySelector('.btn-mp4');
            const mp3Btn = card.querySelector('.btn-mp3');
            const videoQuality = card.querySelector(`.video-quality-${video.video_id}`);
            const audioQuality = card.querySelector(`.audio-quality-${video.video_id}`);
            
            mp4Btn.addEventListener('click', (e) => {
                e.stopPropagation();
                const quality = videoQuality ? videoQuality.value : 'best';
                triggerMediaDownload(video.video_id, 'mp4', quality, mp4Btn, video.url);
            });
            
            mp3Btn.addEventListener('click', (e) => {
                e.stopPropagation();
                const quality = audioQuality ? audioQuality.value : 'best';
                triggerMediaDownload(video.video_id, 'mp3', quality, mp3Btn, video.url);
            });
            
            card.addEventListener('click', () => openVideoDetailModal(video));
            videoGrid.appendChild(card);
        });
    }

    function openVideoDetailModal(video) {
        const tagChipsHtml = video.tags && video.tags.length > 0 
            ? video.tags.map(t => `<span class="tag-chip">${t}</span>`).join('')
            : '<span style="color: var(--text-muted); font-size: 0.85rem;">No tags extracted</span>';
            
        // Build resolution options dynamically
        let modalResolutionOptionsHtml = '<option value="best">Best Video</option>';
        if (video.available_resolutions && video.available_resolutions.length > 0) {
            video.available_resolutions.forEach(res => {
                modalResolutionOptionsHtml += `<option value="${res}">${res}</option>`;
            });
        } else {
            // Fallback standard options
            modalResolutionOptionsHtml += `
                <option value="1080p">1080p</option>
                <option value="720p">720p</option>
                <option value="360p">360p</option>
            `;
        }

        modalBody.innerHTML = `
            <div class="modal-video-layout">
                <div class="modal-thumbnail-wrapper">
                    <img class="modal-thumbnail" src="${video.thumbnail_url || 'https://via.placeholder.com/640x360?text=No+Thumbnail'}" alt="${video.title}">
                    <a href="${video.url}" target="_blank" class="modal-play-btn" title="Watch on YouTube">
                        <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><polygon points="8 5 19 12 8 19 8 5"></polygon></svg>
                    </a>
                </div>
                
                <h3 class="modal-video-title">${video.title}</h3>
                
                <div class="modal-channel-row">
                    <div class="modal-channel-info">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color: var(--primary);"><path d="M22.54 6.42a2.78 2.78 0 0 0-1.95-1.96C18.88 4 12 4 12 4s-6.88 0-8.59.46a2.78 2.78 0 0 0-1.95 1.96A29 29 0 0 0 1 11.75a29 29 0 0 0 .46 5.33A2.78 2.78 0 0 0 3.4 19c1.72.46 8.6.46 8.6.46s6.88 0 8.59-.46a2.78 2.78 0 0 0 1.95-1.96 29 29 0 0 0 .46-5.33 29 29 0 0 0-.46-5.33z"></path></svg>
                        <span class="modal-channel-name">${video.channel_title}</span>
                    </div>
                    <span class="modal-source-badge">Source: ${video.extraction_source.toUpperCase()}</span>
                </div>
                
                <div class="modal-meta-grid">
                    <div class="meta-box">
                        <span class="meta-box-label">Views</span>
                        <span class="meta-box-value">${formatNumber(video.view_count)}</span>
                    </div>
                    <div class="meta-box">
                        <span class="meta-box-label">Likes</span>
                        <span class="meta-box-value">${formatNumber(video.like_count)}</span>
                    </div>
                    <div class="meta-box">
                        <span class="meta-box-label">Duration</span>
                        <span class="meta-box-value">${video.duration}</span>
                    </div>
                    <div class="meta-box">
                        <span class="meta-box-label">Published</span>
                        <span class="meta-box-value">${video.published_at}</span>
                    </div>
                </div>
                
                <div style="display: flex; gap: 1rem; margin: 0.5rem 0;">
                    <div class="download-control" style="flex: 1;">
                        <select class="quality-select media-quality modal-video-quality">
                            ${modalResolutionOptionsHtml}
                        </select>
                        <button class="btn btn-export btn-modal-mp4" style="flex: 1; border: none; border-radius: 0; background: rgba(239, 68, 68, 0.05); padding: 0.5rem;">
                            <span class="btn-spinner">⌛</span> <span>Download MP4</span>
                        </button>
                    </div>
                    <div class="download-control" style="flex: 1;">
                        <select class="quality-select media-quality modal-audio-quality">
                            <option value="best">Best Audio</option>
                            <option value="128k">128 kbps</option>
                            <option value="64k">64 kbps</option>
                        </select>
                        <button class="btn btn-export btn-modal-mp3" style="flex: 1; border: none; border-radius: 0; background: rgba(239, 68, 68, 0.05); padding: 0.5rem;">
                            <span class="btn-spinner">⌛</span> <span>Download MP3</span>
                        </button>
                    </div>
                </div>
                
                <!-- Progress Card Container -->
                <div class="modal-progress-container hidden">
                </div>
                
                <div>
                    <h4 class="modal-section-title">Tags</h4>
                    <div class="tag-chips">${tagChipsHtml}</div>
                </div>
                
                <div>
                    <h4 class="modal-section-title">Description</h4>
                    <div class="modal-description-box">${video.description || 'No description available.'}</div>
                </div>
                
                <div style="margin-top: 0.5rem; text-align: right;">
                    <a href="${video.url}" target="_blank" class="btn btn-export" style="background: var(--primary); color: white; border: none;">
                        Watch on YouTube
                    </a>
                </div>
            </div>
        `;
        
        // Add click listeners to modal download buttons
        const modalMp4Btn = modalBody.querySelector('.btn-modal-mp4');
        const modalMp3Btn = modalBody.querySelector('.btn-modal-mp3');
        const modalVideoQuality = modalBody.querySelector('.modal-video-quality');
        const modalAudioQuality = modalBody.querySelector('.modal-audio-quality');
        
        modalMp4Btn.addEventListener('click', () => {
            const quality = modalVideoQuality ? modalVideoQuality.value : 'best';
            triggerMediaDownload(video.video_id, 'mp4', quality, modalMp4Btn, video.url);
        });
        
        modalMp3Btn.addEventListener('click', () => {
            const quality = modalAudioQuality ? modalAudioQuality.value : 'best';
            triggerMediaDownload(video.video_id, 'mp3', quality, modalMp3Btn, video.url);
        });
        
        videoModal.classList.remove('hidden');
        document.body.style.overflow = 'hidden';
    }

    function closeModal() {
        videoModal.classList.add('hidden');
        document.body.style.overflow = '';
    }

    modalClose.addEventListener('click', closeModal);
    modalBackdrop.addEventListener('click', closeModal);
});
