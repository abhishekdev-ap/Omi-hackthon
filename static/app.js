/**
 * CommitCatcher — Premium Dashboard Logic
 * SSE-powered live detection feed + conversation history.
 * With particle effects, live clock, and ring progress indicators.
 */

const REFRESH_INTERVAL = 15000;
let eventSource = null;
let activeFilter = null;

// Detection type config
const TYPE_CONFIG = {
    promise: { icon: '🔔', label: 'Promise Detected', statId: 'stat-promises', color: '#f59e0b' },
    decision: { icon: '⚖️', label: 'Decision Made', statId: 'stat-decisions', color: '#6366f1' },
    task: { icon: '📋', label: 'Task Assigned', statId: 'stat-tasks', color: '#10b981' },
    blocker: { icon: '🚧', label: 'Blocker Raised', statId: 'stat-blockers', color: '#ef4444' },
};

// Running counts
let counts = { promise: 0, decision: 0, task: 0, blocker: 0 };
let totalDetections = 0;


// ── Init ────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
    initParticles();
    updateClock();
    setInterval(updateClock, 1000);
    connectSSE();
    loadExistingDetections();
    fetchEntries();
    setInterval(fetchEntries, REFRESH_INTERVAL);
});


// ── Live Clock ──────────────────────────────────────────────────

function updateClock() {
    const el = document.getElementById('live-clock');
    if (!el) return;
    const now = new Date();
    el.textContent = now.toLocaleTimeString('en-IN', {
        hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true
    });
}


// ── Particle System ─────────────────────────────────────────────

function initParticles() {
    const canvas = document.getElementById('particles-canvas');
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    let particles = [];
    const PARTICLE_COUNT = 40;

    function resize() {
        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;
    }
    resize();
    window.addEventListener('resize', resize);

    // Create particles
    for (let i = 0; i < PARTICLE_COUNT; i++) {
        particles.push({
            x: Math.random() * canvas.width,
            y: Math.random() * canvas.height,
            vx: (Math.random() - 0.5) * 0.3,
            vy: (Math.random() - 0.5) * 0.3,
            r: Math.random() * 1.5 + 0.5,
            alpha: Math.random() * 0.3 + 0.05,
        });
    }

    function draw() {
        ctx.clearRect(0, 0, canvas.width, canvas.height);

        // Draw connections
        for (let i = 0; i < particles.length; i++) {
            for (let j = i + 1; j < particles.length; j++) {
                const dx = particles[i].x - particles[j].x;
                const dy = particles[i].y - particles[j].y;
                const dist = Math.sqrt(dx * dx + dy * dy);
                if (dist < 150) {
                    ctx.beginPath();
                    ctx.moveTo(particles[i].x, particles[i].y);
                    ctx.lineTo(particles[j].x, particles[j].y);
                    ctx.strokeStyle = `rgba(99, 102, 241, ${0.06 * (1 - dist / 150)})`;
                    ctx.lineWidth = 0.5;
                    ctx.stroke();
                }
            }
        }

        // Draw & move particles
        particles.forEach(p => {
            ctx.beginPath();
            ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
            ctx.fillStyle = `rgba(139, 92, 246, ${p.alpha})`;
            ctx.fill();

            p.x += p.vx;
            p.y += p.vy;

            if (p.x < 0 || p.x > canvas.width) p.vx *= -1;
            if (p.y < 0 || p.y > canvas.height) p.vy *= -1;
        });

        requestAnimationFrame(draw);
    }
    draw();
}


// ── SSE Connection ──────────────────────────────────────────────

function connectSSE() {
    const badge = document.getElementById('connection-badge');
    const text = document.getElementById('connection-text');

    eventSource = new EventSource('/events');

    eventSource.onopen = () => {
        badge.classList.remove('disconnected');
        text.textContent = 'Live';
    };

    eventSource.onmessage = (event) => {
        try {
            const data = JSON.parse(event.data);
            if (data.type === 'heartbeat') return;
            if (data._type === 'goal_match') {
                addGoalMatch(data, true);
            } else {
                addDetection(data, true);
            }
        } catch (e) {
            console.error('SSE parse error:', e);
        }
    };

    eventSource.onerror = () => {
        badge.classList.add('disconnected');
        text.textContent = 'Reconnecting...';
    };
}


// ── Goal Match Display ──────────────────────────────────────────────

function addGoalMatch(match, isNew) {
    const feed = document.getElementById('live-feed');
    const empty = document.getElementById('live-empty');
    empty.style.display = 'none';

    const icon = match.icon || '🎯';
    const category = match.category || 'Goal';
    const insight = match.insight || '';
    const speaker = match.speaker || '';

    const item = document.createElement('div');
    item.className = `detection-item goal-match${isNew ? ' new' : ''}`;
    item.style.cursor = 'pointer';
    item.onclick = () => item.classList.toggle('expanded');

    item.innerHTML = `
        <div class="detection-type goal-match-type">
            ${icon} GOAL: ${escapeHtml(category)}
        </div>
        <div class="detection-text goal-insight">${escapeHtml(insight)}</div>
        <div class="detection-meta">
            <span class="detection-speaker">${escapeHtml(speaker)}</span>
            <span class="detection-time">${formatTime(match.timestamp)}</span>
        </div>
    `;

    feed.insertBefore(item, feed.firstChild);

    if (isNew) {
        setTimeout(() => item.classList.remove('new'), 2000);
        pulseWaveform();
    }

    // Update total count badge
    totalDetections++;
    const countBadge = document.getElementById('detection-count');
    if (countBadge) {
        countBadge.textContent = `${totalDetections} total`;
    }
}


// ── Load Existing Detections ────────────────────────────────────

async function loadExistingDetections() {
    try {
        const res = await fetch('/detections');
        const data = await res.json();
        (data.detections || []).forEach(d => addDetection(d, false));
    } catch (e) {
        console.error('Failed to load detections:', e);
    }
}


// ── Add Detection to Live Feed ──────────────────────────────────

function addDetection(detection, isNew) {
    const feed = document.getElementById('live-feed');
    const empty = document.getElementById('live-empty');
    empty.style.display = 'none';

    const type = detection.type || 'promise';
    const config = TYPE_CONFIG[type] || TYPE_CONFIG.promise;

    // Update count
    counts[type] = (counts[type] || 0) + 1;
    totalDetections++;

    const statEl = document.getElementById(config.statId);
    if (statEl) {
        statEl.textContent = counts[type];
        // Flash animation on stat card
        if (isNew) {
            const card = statEl.closest('.stat-card');
            card.classList.remove('flash');
            void card.offsetWidth;
            card.classList.add('flash');
        }
    }

    // Update ring progress (max visual at 10)
    updateRingProgress();

    // Update detection count badge
    const countBadge = document.getElementById('detection-count');
    if (countBadge) {
        countBadge.textContent = `${totalDetections} total`;
    }

    const item = document.createElement('div');
    item.className = `detection-item ${type}${isNew ? ' new' : ''}`;
    item.setAttribute('data-type', type);
    item.onclick = () => item.classList.toggle('expanded');
    item.style.cursor = 'pointer';

    const confidence = detection.confidence ? `${Math.round(detection.confidence * 100)}%` : '';
    const confidenceHtml = confidence ? `<span class="detection-confidence">${confidence}</span>` : '';

    // Goal insight line (if Gemini matched to a goal)
    const goalHtml = detection.goal_category
        ? `<div class="detection-goal-tag">${detection.goal_category}${detection.goal_insight ? ' — ' + escapeHtml(detection.goal_insight) : ''}</div>`
        : '';

    item.innerHTML = `
        <div class="detection-type ${type}">
            ${config.icon} ${config.label}
            ${confidenceHtml}
        </div>
        <div class="detection-text">${escapeHtml(detection.text || '')}</div>
        ${goalHtml}
        <div class="detection-meta">
            <span class="detection-speaker">${escapeHtml(detection.speaker || '')}</span>
            <span class="detection-time">${formatTime(detection.timestamp)}</span>
        </div>
        <div class="detection-details">
            <div class="detail-row"><strong>Type</strong> ${type.charAt(0).toUpperCase() + type.slice(1)}</div>
            ${confidence ? `<div class="detail-row"><strong>AI Confidence</strong> ${confidence}</div>` : ''}
            ${detection.speaker ? `<div class="detail-row"><strong>Speaker</strong> ${escapeHtml(detection.speaker)}</div>` : ''}
            ${detection.session_id ? `<div class="detail-row"><strong>Session</strong> ${detection.session_id.slice(0, 8)}...</div>` : ''}
            ${detection.goal_category ? `<div class="detail-row"><strong>Goal</strong> ${detection.goal_category}</div>` : ''}
            ${detection.goal_insight ? `<div class="detail-row"><strong>Insight</strong> ${escapeHtml(detection.goal_insight)}</div>` : ''}
        </div>
    `;

    // Respect active filter
    if (activeFilter && type !== activeFilter) {
        item.style.display = 'none';
    }

    // Insert at top
    feed.insertBefore(item, feed.firstChild);

    // Remove 'new' class after animation
    if (isNew) {
        setTimeout(() => item.classList.remove('new'), 2000);
        playNotificationSound(type);
        // Pulse the waveform
        pulseWaveform();
    }

    // Keep feed manageable (max 50 items)
    while (feed.children.length > 50) {
        feed.removeChild(feed.lastChild);
    }
}


// ── Ring Progress ───────────────────────────────────────────────

function updateRingProgress() {
    const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
    const maxRing = 97; // max stroke-dasharray

    Object.keys(counts).forEach(type => {
        const pct = Math.min((counts[type] / Math.max(total, 1)) * maxRing, maxRing);
        const ringClass = `.${type}-ring`;
        const ring = document.querySelector(ringClass);
        if (ring) {
            ring.setAttribute('stroke-dasharray', `${pct},100`);
        }
    });
}


// ── Waveform Pulse ──────────────────────────────────────────────

function pulseWaveform() {
    const waveform = document.getElementById('waveform-bar');
    if (waveform) {
        waveform.style.opacity = '1';
        setTimeout(() => { waveform.style.opacity = '0.6'; }, 800);
    }
}


// ── Sound Effect ────────────────────────────────────────────────

function playNotificationSound(type) {
    try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();

        osc.connect(gain);
        gain.connect(ctx.destination);

        const freqs = { promise: 587, decision: 659, task: 523, blocker: 440 };
        osc.frequency.value = freqs[type] || 523;
        osc.type = 'sine';

        gain.gain.setValueAtTime(0.06, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);

        osc.start(ctx.currentTime);
        osc.stop(ctx.currentTime + 0.35);
    } catch (e) { /* ignore audio errors */ }
}


// ── Filter by Type (stat card click) ────────────────────────────

function filterByType(type) {
    const cards = document.querySelectorAll('.stat-card');

    if (activeFilter === type) {
        activeFilter = null;
        cards.forEach(c => c.classList.remove('active-filter'));
        document.querySelectorAll('.detection-item').forEach(item => {
            item.style.display = '';
        });
    } else {
        activeFilter = type;
        cards.forEach(c => c.classList.remove('active-filter'));
        const activeCard = document.querySelector(`.stat-${type}s`);
        if (activeCard) activeCard.classList.add('active-filter');

        document.querySelectorAll('.detection-item').forEach(item => {
            item.style.display = item.getAttribute('data-type') === type ? '' : 'none';
        });
    }
}


// ── Clear Detections ────────────────────────────────────────────

async function clearDetections() {
    try {
        await fetch('/detections/clear', { method: 'POST' });
        document.getElementById('live-feed').innerHTML = '';
        document.getElementById('live-empty').style.display = 'flex';
        counts = { promise: 0, decision: 0, task: 0, blocker: 0 };
        totalDetections = 0;
        Object.values(TYPE_CONFIG).forEach(c => {
            document.getElementById(c.statId).textContent = '0';
        });
        const countBadge = document.getElementById('detection-count');
        if (countBadge) countBadge.textContent = '';
        updateRingProgress();
    } catch (e) {
        console.error('Failed to clear:', e);
    }
}


// ── Fetch Conversation History ──────────────────────────────────

async function fetchEntries() {
    try {
        const res = await fetch('/entries');
        const data = await res.json();
        renderEntries(data.entries || []);
    } catch (e) {
        console.error('Failed to fetch entries:', e);
    }
}

function renderEntries(entries) {
    const timeline = document.getElementById('timeline');
    const empty = document.getElementById('history-empty');

    if (entries.length === 0) {
        empty.style.display = 'block';
        timeline.innerHTML = '';
        return;
    }

    empty.style.display = 'none';
    timeline.innerHTML = entries.map((e, i) => createEntryCard(e, i)).join('');
}


// ── Entry Card Builder ──────────────────────────────────────────

function createEntryCard(entry, index) {
    const time = formatTime(entry.timestamp);
    const emoji = entry.emoji || '📋';
    const title = entry.title || 'Untitled';
    const summary = entry.summary || '';
    const category = entry.category || 'general';
    const isLive = entry._live === true;
    const liveBadge = isLive
        ? '<span style="display:inline-flex;align-items:center;gap:4px;font-size:0.65rem;color:#ef4444;font-weight:700;margin-left:8px"><span style="width:6px;height:6px;border-radius:50%;background:#ef4444;display:inline-block;animation:pulse-red 1.5s ease-in-out infinite"></span>LIVE</span>'
        : '';

    let linksHtml = '';
    if (entry.notion_url) linksHtml += `<a href="${entry.notion_url}" target="_blank" class="entry-link">📝 Notion</a>`;
    if (entry.github_url) linksHtml += `<a href="${entry.github_url}" target="_blank" class="entry-link">🐙 GitHub</a>`;

    return `
    <div class="entry-card" onclick="toggleCard(this)">
        <div class="entry-header">
            <div class="entry-title-group">
                <div class="entry-emoji">${emoji}</div>
                <div>
                    <div class="entry-title">${escapeHtml(title)}${liveBadge}</div>
                    <div class="entry-summary">${escapeHtml(summary)}</div>
                    <div class="entry-meta">
                        <span class="entry-time">${time}</span>
                        <span class="entry-tag">${escapeHtml(category)}</span>
                    </div>
                </div>
            </div>
            <div style="display:flex;align-items:center;gap:8px;">
                ${linksHtml}
                <svg class="entry-chevron" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="6 9 12 15 18 9"></polyline></svg>
            </div>
        </div>
        <div class="entry-body">
            <div class="entry-content">${buildSections(entry)}</div>
        </div>
    </div>`;
}

function buildSections(entry) {
    let html = '';
    if (entry.yesterday?.length) html += buildSection('✅ Completed', entry.yesterday, 'green');
    if (entry.today?.length) html += buildSection('🎯 Planned', entry.today, 'blue');
    if (entry.blockers?.length) html += buildSection('🚧 Blockers', entry.blockers, 'red');
    if (entry.decisions?.length) html += buildDecisions(entry.decisions);
    if (entry.action_items?.length) html += buildSection('📋 Action Items', entry.action_items, 'purple');
    return html;
}

function buildSection(title, items, color) {
    const itemsHtml = items.map(item => {
        const desc = typeof item === 'string' ? item : (item.description || item.decision || '');
        const owner = typeof item === 'object' ? (item.owner || '') : '';
        const ownerHtml = owner ? `<span class="item-owner">@${escapeHtml(owner)}</span>` : '';
        return `<div class="section-item"><div class="item-dot ${color}"></div><span>${escapeHtml(desc)}</span>${ownerHtml}</div>`;
    }).join('');
    return `<div class="section"><div class="section-title">${title}</div><div class="section-items">${itemsHtml}</div></div>`;
}

function buildDecisions(decisions) {
    const items = decisions.map(d => {
        const text = typeof d === 'string' ? d : (d.decision || '');
        const rationale = typeof d === 'object' ? (d.rationale || '') : '';
        const rHtml = rationale ? `<div style="font-size:0.73rem;color:var(--text-muted);margin-top:3px;line-height:1.4">${escapeHtml(rationale)}</div>` : '';
        return `<div class="section-item"><div class="item-dot yellow"></div><div>${escapeHtml(text)}${rHtml}</div></div>`;
    }).join('');
    return `<div class="section"><div class="section-title">⚖️ Key Decisions</div><div class="section-items">${items}</div></div>`;
}


// ── Helpers ─────────────────────────────────────────────────────

function toggleCard(card) { card.classList.toggle('expanded'); }

function formatTime(ts) {
    if (!ts) return '';
    const d = new Date(ts);
    const diff = Date.now() - d;
    if (diff < 60000) return 'Just now';
    if (diff < 3600000) return `${Math.floor(diff / 60000)}m ago`;
    if (diff < 86400000) return `${Math.floor(diff / 3600000)}h ago`;
    return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text || '';
    return div.innerHTML;
}
